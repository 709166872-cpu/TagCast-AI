import random
import math
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import func as sa_func, case, literal
from typing import List, Optional
from datetime import datetime
from app.database import get_db
from app.models.user import User
from app.models.dataset import Dataset, DatasetSample
from app.models.annotation import (
    AnnotationProject, AnnotationTemplate, ProjectMember, AnnotationTask, ReviewRecord,
    ProjectType, ProjectStatus, AnnotationTaskStatus, derive_modality_method
)
from app.models.system import Notification
from app.schemas.annotation import (
    AnnotationProjectCreate, AnnotationProjectUpdate, AnnotationProjectResponse,
    AnnotationTemplateCreate, AnnotationTemplateUpdate, AnnotationTemplateResponse,
    ProjectMemberBase, ProjectMemberResponse,
    AnnotationSubmit, AnnotationReview, DraftSave, AISuggestRequest,
    WorkspaceQueueItem, ReviewQueueItem,
    AssignRequest, BatchConfirm,
)
from app.dependencies import get_current_user

router = APIRouter(prefix="/api/annotation", tags=["数据标注"])


# (modality, annotation_method) → legacy ProjectType, used only to back-fill the
# legacy project_type column so existing NOT NULL dev schemas keep accepting
# inserts. The real behaviour is driven by modality + annotation_method.
_METHOD_TO_LEGACY = {
    ("text", "handwrite"): ProjectType.QA,
    ("text", "label"): ProjectType.CLASSIFICATION,
    ("text", "score"): ProjectType.CLASSIFICATION,
    ("text", "rank"): ProjectType.QA,
    ("image", "bbox2d"): ProjectType.DETECTION,
    ("image", "label"): ProjectType.CLASSIFICATION,
    ("image", "score"): ProjectType.CLASSIFICATION,
    ("image", "handwrite"): ProjectType.VQA,
    ("audio", "label"): ProjectType.TRANSCRIPTION,
    ("audio", "score"): ProjectType.TRANSCRIPTION,
    ("audio", "handwrite"): ProjectType.TRANSCRIPTION,
    ("video", "frame"): ProjectType.TRACKING,
    ("video", "score"): ProjectType.TRACKING,
    ("video", "handwrite"): ProjectType.TRACKING,
    ("point_cloud", "cuboid3d"): ProjectType.DETECTION,
    ("point_cloud", "tracking3d"): ProjectType.TRACKING,
}

_MANAGER_ROLES = ("admin", "super_admin", "project_manager")


def _can_qc(user: User, project: AnnotationProject, task: AnnotationTask) -> bool:
    """质检授权（基于任务，而非全局角色）：管理员/项目经理、项目创建者、被指派为该任务质检员，
    或（任务未指派质检员时）拥有全局质检员角色者均可质检。"""
    if user.role.value in _MANAGER_ROLES:
        return True
    if project and project.created_by == user.id:
        return True
    if task.reviewer_id == user.id:
        return True
    if task.reviewer_id is None and user.role.value == "reviewer":
        return True
    return False


def _can_audit(user: User, project: AnnotationProject) -> bool:
    """审核授权：仅管理员/项目经理或项目创建者。"""
    if user.role.value in _MANAGER_ROLES:
        return True
    if project and project.created_by == user.id:
        return True
    return False


def _can_view_project(db: Session, user: User, project: AnnotationProject) -> bool:
    """详情/导出查看授权：管理员/项目经理、创建者，或在项目中有任务/成员身份者。"""
    if user.role.value in _MANAGER_ROLES:
        return True
    if project and project.created_by == user.id:
        return True
    is_member = db.query(ProjectMember.id).filter(
        ProjectMember.project_id == project.id,
        ProjectMember.user_id == user.id,
    ).first()
    if is_member:
        return True
    has_task = db.query(AnnotationTask.id).filter(
        AnnotationTask.project_id == project.id,
        (AnnotationTask.annotator_id == user.id) | (AnnotationTask.reviewer_id == user.id),
    ).first()
    return bool(has_task)


def _notify(db: Session, user_ids, title: str, content: str = None,
            link: str = None, notif_type: str = "info"):
    """Create notification rows for a set of user ids (de-duplicated, skips None).
    The caller is responsible for committing the session."""
    seen = set()
    for uid in user_ids or []:
        if uid is None or uid in seen:
            continue
        seen.add(uid)
        db.add(Notification(
            user_id=uid, title=title, content=content, type=notif_type, link=link,
        ))


# ── 三级流程阶段计算（标注→质检→审核），用于 projects.html 进度列 ──
_STAGE_STATUSES = ("pending", "annotating", "submitted", "qc_passed", "reviewed", "rejected")


def _status_counts_for_projects(db: Session, project_ids):
    """Return {project_id: {status->count, total, sampled, qc_pending}} for the
    given projects in a single grouped pass.

    - sampled    = tasks selected for QC (reviewer_id not null), any status
    - qc_pending = sampled tasks still awaiting a QC decision (status SUBMITTED)
    """
    out = {pid: {s: 0 for s in _STAGE_STATUSES} for pid in project_ids}
    for d in out.values():
        d["total"] = 0
        d["sampled"] = 0
        d["qc_pending"] = 0
    if not project_ids:
        return out
    rows = db.query(
        AnnotationTask.project_id, AnnotationTask.status, AnnotationTask.reviewer_id,
    ).filter(AnnotationTask.project_id.in_(project_ids)).all()
    for pid, st, rev_id in rows:
        d = out.get(pid)
        if d is None:
            continue
        sv = st.value if hasattr(st, "value") else st
        if sv in d:
            d[sv] += 1
        d["total"] += 1
        if rev_id is not None:
            d["sampled"] += 1
            if sv == "submitted":
                d["qc_pending"] += 1
    return out


def _compute_stage(counts: dict, project: AnnotationProject = None) -> dict:
    """Decide which pipeline stage a project is in and the progress to show.

    Status-driven (flow-agnostic — works for both per-task audit and batch-confirm):
      - 还有未标注/被打回(rejected)的           → 标注阶段（标注进度）
      - 标注完成、仍有抽检任务待质检             → 质检阶段（抽检质检进度）
      - 质检完成（无待质检）、审核未全部通过     → 审核阶段（审核进度）
      - 全部审核通过                             → 完成
    质检打回 → 任务变 rejected → 回到标注阶段；
    审核打回重质检 → qc_passed 变回 submitted(有质检员) → 回到质检阶段（由状态自然驱动）。
    """
    total = counts.get("total", 0)
    if total == 0:
        return {"stage": "empty", "done": 0, "total": 0}

    anno_todo = counts["pending"] + counts["annotating"] + counts["rejected"]
    submitted = counts["submitted"]
    qc_passed = counts["qc_passed"]
    reviewed = counts["reviewed"]
    sampled = counts["sampled"]
    qc_pending = counts.get("qc_pending", 0)
    anno_done = submitted + qc_passed + reviewed

    if anno_todo > 0:
        return {"stage": "annotation", "done": anno_done, "total": total}
    if reviewed >= total:
        return {"stage": "done", "done": reviewed, "total": total}
    if qc_pending > 0:
        # 质检阶段：进度基于抽检到的任务（无抽检则以全部为分母）
        denom = sampled if sampled > 0 else total
        done = min(qc_passed + reviewed, denom)
        return {"stage": "qc", "done": done, "total": denom}
    # 质检已无待办 → 审核阶段
    return {"stage": "audit", "done": reviewed, "total": total}


def _batch_size(project: AnnotationProject) -> int:
    """Return the configured batch size for a project (default 9999 = no batching)."""
    cfg = (project.config or {}) if project else {}
    return int(cfg.get("batch_size") or 9999)


def _task_batch_map(db: Session, project_id: int, batch_size: int) -> dict:
    """Return {task_id: batch_number} for all tasks in a project.
    Batches are assigned by task creation order (ORDER BY id)."""
    task_ids = [
        r[0] for r in db.query(AnnotationTask.id).filter(
            AnnotationTask.project_id == project_id
        ).order_by(AnnotationTask.id).all()
    ]
    return {tid: (i // batch_size) + 1 for i, tid in enumerate(task_ids)}


def _batch_statuses(db: Session, project_id: int, project: AnnotationProject):
    """Compute per-batch status summary for a project."""
    bs = _batch_size(project)
    bmap = _task_batch_map(db, project_id, bs)
    if not bmap:
        return []

    tasks = db.query(
        AnnotationTask.id, AnnotationTask.status, AnnotationTask.reviewer_id,
    ).filter(AnnotationTask.project_id == project_id).all()

    cfg = (project.config or {}) if project else {}
    qc_confirmed = set(cfg.get("qc_confirmed_batches") or [])
    audit_passed = set(cfg.get("audit_passed_batches") or [])
    audit_rejected = set(cfg.get("audit_rejected_batches") or [])

    batches = {}
    for tid, st, rev_id in tasks:
        bn = bmap.get(tid)
        if bn is None:
            continue
        b = batches.setdefault(bn, {
            "batch_number": bn, "total": 0, "pending": 0, "submitted": 0,
            "qc_passed": 0, "reviewed": 0, "rejected": 0, "sampled": 0,
        })
        b["total"] += 1
        sv = st.value if hasattr(st, "value") else st
        if sv in ("pending", "annotating"):
            b["pending"] += 1
        elif sv == "submitted":
            b["submitted"] += 1
        elif sv == "qc_passed":
            b["qc_passed"] += 1
        elif sv == "reviewed":
            b["reviewed"] += 1
        elif sv == "rejected":
            b["rejected"] += 1
        if rev_id is not None:
            b["sampled"] += 1

    result = []
    for bn in sorted(batches.keys()):
        b = batches[bn]
        anno_done = (b["pending"] == 0 and b["rejected"] == 0)
        b["anno_complete"] = anno_done
        b["qc_confirmed"] = bn in qc_confirmed
        b["audit_passed"] = bn in audit_passed
        b["audit_rejected"] = bn in audit_rejected
        if bn in audit_passed:
            b["stage"] = "completed"
        elif bn in audit_rejected:
            b["stage"] = "audit_rejected"
        elif bn in qc_confirmed:
            b["stage"] = "audit_ready"
        elif anno_done and b["submitted"] + b["qc_passed"] + b["reviewed"] > 0:
            b["stage"] = "qc_ready"
        else:
            b["stage"] = "annotating"
        result.append(b)
    return result


# ── Status ordering for queue display (active first, done at end) ──
_STATUS_ORDER = {
    "rejected": 0, "pending": 1, "annotating": 2,
    "submitted": 3, "qc_passed": 4, "reviewed": 5,
}
_DONE_STATUSES = {"submitted", "qc_passed", "reviewed"}


def _sample_preview(sample) -> str:
    """A short human-readable preview for a sample row (filename or first text value)."""
    if not sample or not isinstance(sample.raw_data, dict):
        return f"样本 #{getattr(sample, 'id', '?')}"
    data = sample.raw_data
    val = data.get("filename")
    if not val:
        for v in data.values():
            if isinstance(v, str) and v.strip():
                val = v
                break
            if v not in (None, "", [], {}):
                val = v
                break
    text = str(val) if val is not None else f"样本 #{sample.id}"
    return text[:60]


@router.get("/projects", response_model=List[AnnotationProjectResponse])
def list_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    project_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(AnnotationProject)

    if current_user.role.value not in ("admin", "project_manager"):
        member_project_ids = [
            m.project_id for m in db.query(ProjectMember.project_id).filter(
                ProjectMember.user_id == current_user.id
            ).all()
        ]
        # Also include projects where the user holds any task (as annotator or
        # reviewer) so a member row deletion doesn't hide projects they work on.
        task_project_ids = [
            r[0] for r in db.query(AnnotationTask.project_id).filter(
                (AnnotationTask.annotator_id == current_user.id) |
                (AnnotationTask.reviewer_id == current_user.id)
            ).distinct().all()
        ]
        visible_ids = set(member_project_ids) | set(task_project_ids)
        query = query.filter(
            (AnnotationProject.created_by == current_user.id) |
            (AnnotationProject.id.in_(visible_ids) if visible_ids else False)
        )

    if status:
        query = query.filter(AnnotationProject.status == status)
    if project_type:
        query = query.filter(AnnotationProject.project_type == project_type)

    projects = query.offset(skip).limit(limit).all()

    # Attach pipeline stage + stage-specific progress (标注/质检/审核) for the list UI.
    counts_map = _status_counts_for_projects(db, [p.id for p in projects])
    for p in projects:
        stage = _compute_stage(counts_map.get(p.id, {"total": 0}), p)
        p.pipeline_stage = stage["stage"]
        p.stage_done = stage["done"]
        p.stage_total = stage["total"]
    return projects


@router.post("/projects", response_model=AnnotationProjectResponse)
def create_project(
    project_data: AnnotationProjectCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == project_data.dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found"
        )

    data = project_data.dict()
    modality = data.get("modality")
    method = data.get("annotation_method")
    if not modality or not method:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="modality 与 annotation_method 为必填项"
        )

    # Validate re-annotation source if provided.
    if data.get("source_project_id"):
        src = db.query(AnnotationProject).filter(
            AnnotationProject.id == data["source_project_id"]
        ).first()
        if not src:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source project not found")

    # Back-fill legacy project_type so the (possibly NOT NULL) column is satisfied.
    if not data.get("project_type"):
        data["project_type"] = _METHOD_TO_LEGACY.get((modality, method), ProjectType.CLASSIFICATION)
    data["config"] = data.get("config") or {}

    db_project = AnnotationProject(
        **data,
        created_by=current_user.id,
        status=ProjectStatus.DRAFT,
        total_count=0  # tasks assigned later; 0 until assignment so "可分配剩余" is accurate
    )
    db.add(db_project)
    db.commit()
    db.refresh(db_project)
    return db_project


@router.get("/projects/{project_id}", response_model=AnnotationProjectResponse)
def get_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found"
        )
    return project


@router.put("/projects/{project_id}", response_model=AnnotationProjectResponse)
def update_project(
    project_id: int,
    project_data: AnnotationProjectUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found"
        )
    
    if project.created_by != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to update this project"
        )
    
    update_data = project_data.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(project, field, value)
    
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(project)
    return project


@router.delete("/projects/{project_id}")
def delete_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found"
        )

    if project.created_by != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to delete this project"
        )

    try:
        task_ids = [t.id for t in db.query(AnnotationTask.id).filter(
            AnnotationTask.project_id == project_id
        ).all()]
        if task_ids:
            db.query(ReviewRecord).filter(ReviewRecord.task_id.in_(task_ids)).delete(synchronize_session=False)
        db.query(AnnotationTask).filter(AnnotationTask.project_id == project_id).delete()
        db.query(ProjectMember).filter(ProjectMember.project_id == project_id).delete()
        db.delete(project)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"message": "Project deleted successfully"}


@router.post("/projects/{project_id}/members", response_model=ProjectMemberResponse)
def add_project_member(
    project_id: int,
    member_data: ProjectMemberBase,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found"
        )
    
    existing_member = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == member_data.user_id
    ).first()
    
    if existing_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is already a member of this project"
        )
    
    db_member = ProjectMember(
        project_id=project_id,
        user_id=member_data.user_id,
        role=member_data.role
    )
    db.add(db_member)
    db.commit()
    db.refresh(db_member)
    return db_member


@router.get("/projects/{project_id}/members", response_model=List[ProjectMemberResponse])
def list_project_members(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    members = db.query(ProjectMember).filter(ProjectMember.project_id == project_id).all()
    return members


@router.get("/templates", response_model=List[AnnotationTemplateResponse])
def list_templates(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(AnnotationTemplate)
    if current_user.role.value not in ("admin", "project_manager"):
        query = query.filter(AnnotationTemplate.created_by == current_user.id)
    templates = query.offset(skip).limit(limit).all()
    return templates


@router.post("/templates", response_model=AnnotationTemplateResponse)
def create_template(
    template_data: AnnotationTemplateCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    db_template = AnnotationTemplate(
        **template_data.dict(),
        created_by=current_user.id
    )
    db.add(db_template)
    db.commit()
    db.refresh(db_template)
    return db_template


@router.get("/templates/{template_id}", response_model=AnnotationTemplateResponse)
def get_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    template = db.query(AnnotationTemplate).filter(AnnotationTemplate.id == template_id).first()
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )
    return template


@router.put("/templates/{template_id}", response_model=AnnotationTemplateResponse)
def update_template(
    template_id: int,
    template_data: AnnotationTemplateUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    template = db.query(AnnotationTemplate).filter(AnnotationTemplate.id == template_id).first()
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )

    if template.created_by != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to update this template"
        )

    update_data = template_data.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(template, field, value)

    template.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(template)
    return template


@router.delete("/templates/{template_id}")
def delete_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    template = db.query(AnnotationTemplate).filter(AnnotationTemplate.id == template_id).first()
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )

    if template.created_by != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to delete this template"
        )

    db.delete(template)
    db.commit()
    return {"message": "Template deleted successfully"}


# ---- 任务分配 ----

@router.post("/projects/{project_id}/assign")
def assign_tasks(
    project_id: int,
    body: Optional[AssignRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if project.created_by != current_user.id and current_user.role.value not in ("admin", "super_admin", "project_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    already_assigned = set(
        r[0] for r in db.query(AnnotationTask.sample_id).filter(
            AnnotationTask.project_id == project_id
        ).all()
    )
    unassigned = db.query(DatasetSample).filter(
        DatasetSample.dataset_id == project.dataset_id,
        ~DatasetSample.id.in_(already_assigned) if already_assigned else True
    ).order_by(DatasetSample.sample_index).all()

    # Re-annotation (从已标注任务重标注): seed each new task's draft from the
    # source project's prior annotation results, keyed by sample.
    baseline = {}
    if project.source_project_id:
        for st in db.query(AnnotationTask).filter(
            AnnotationTask.project_id == project.source_project_id
        ).all():
            if st.annotation_result:
                baseline[st.sample_id] = st.annotation_result

    def _ensure_member(user_id: int, role: str):
        m = db.query(ProjectMember).filter(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        ).first()
        if m is None:
            m = ProjectMember(project_id=project_id, user_id=user_id, role=role)
            db.add(m)
            db.flush()
        elif m.role != role:
            m.role = role
        return m

    tasks = []
    member_task_counts = {}

    if body and body.assignments:
        # ── Targeted assignment: give each listed user a specific number of tasks ──
        ptr = 0
        for spec in body.assignments:
            _ensure_member(spec.user_id, spec.role or "annotator")
            if (spec.role or "annotator") != "annotator":
                continue  # reviewers don't get annotation tasks
            n = spec.count or 0
            if n <= 0:
                continue
            chunk = unassigned[ptr:ptr + n]
            ptr += len(chunk)
            for sample in chunk:
                tasks.append(AnnotationTask(
                    project_id=project_id, sample_id=sample.id, annotator_id=spec.user_id,
                    status=AnnotationTaskStatus.PENDING, draft=baseline.get(sample.id),
                ))
                member_task_counts[spec.user_id] = member_task_counts.get(spec.user_id, 0) + 1
            if ptr >= len(unassigned):
                break
    else:
        # ── Legacy round-robin: distribute all unassigned samples among annotators ──
        members = db.query(ProjectMember).filter(
            ProjectMember.project_id == project_id,
            ProjectMember.role == "annotator",
        ).all()
        if not members:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No annotators in project")
        if not unassigned:
            return {"message": "All samples already assigned", "assigned": 0}
        for i, sample in enumerate(unassigned):
            member = members[i % len(members)]
            tasks.append(AnnotationTask(
                project_id=project_id, sample_id=sample.id, annotator_id=member.user_id,
                status=AnnotationTaskStatus.PENDING, draft=baseline.get(sample.id),
            ))
            member_task_counts[member.user_id] = member_task_counts.get(member.user_id, 0) + 1

    if tasks:
        db.add_all(tasks)
        db.flush()
        for user_id, delta in member_task_counts.items():
            db.query(ProjectMember).filter(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user_id,
            ).update(
                {ProjectMember.assigned_count: sa_func.coalesce(ProjectMember.assigned_count, 0) + delta},
                synchronize_session="fetch",
            )

    actual_total = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.project_id == project_id
    ).scalar()
    project.total_count = actual_total
    if tasks:
        project.status = ProjectStatus.ACTIVE
    db.commit()

    return {"message": f"已分配 {len(tasks)} 条任务", "assigned": len(tasks)}


@router.post("/projects/{project_id}/assign-reviewers")
def assign_reviewers(
    project_id: int,
    body: AssignRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Assign tasks to specific quality-check reviewers by count.

    A person may be BOTH an annotator and a reviewer of the same project, so
    reviewers can be assigned **before** annotation is finished — the QC task
    simply waits in a 「待开始」 state until the annotation is submitted.  The
    candidate pool is therefore every not-yet-finished task that has no reviewer
    yet (any status except the terminal REVIEWED), in id order.  Assigning a
    reviewer never touches annotation tasks (annotator_id stays intact)."""
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.created_by != current_user.id and current_user.role.value not in ("admin", "super_admin", "project_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    # Tasks not yet assigned to any reviewer and not already fully reviewed.
    # (Self-QC is allowed — we don't exclude a user's own annotations.)
    assignable = db.query(AnnotationTask).filter(
        AnnotationTask.project_id == project_id,
        AnnotationTask.reviewer_id.is_(None),
        AnnotationTask.status != AnnotationTaskStatus.REVIEWED,
    ).order_by(AnnotationTask.id).all()

    assigned_total = 0
    ptr = 0
    for spec in (body.assignments or []):
        # Ensure a membership row exists (for project visibility) without
        # clobbering an existing annotator role — the UI derives annotator vs
        # reviewer sections from actual task assignments, not from this field.
        m = db.query(ProjectMember).filter(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == spec.user_id,
        ).first()
        if m is None:
            db.add(ProjectMember(project_id=project_id, user_id=spec.user_id, role="reviewer"))
            db.flush()

        pool_size = spec.count or 0
        if pool_size <= 0:
            continue
        chunk = assignable[ptr:ptr + pool_size]
        ptr += len(chunk)

        # Sampling: if sample_rate provided (5-100%), randomly select that %
        rate = spec.sample_rate
        if rate and 5 <= rate <= 100 and rate < 100:
            actual = max(1, len(chunk) * rate // 100)
            chunk = random.sample(chunk, min(actual, len(chunk)))
        # else: assign all (100% = no sampling)

        for task in chunk:
            task.reviewer_id = spec.user_id
            assigned_total += 1
        if ptr >= len(assignable):
            break

    db.commit()
    return {"message": f"已分配 {assigned_total} 条质检任务（抽检）", "assigned": assigned_total, "pool": ptr, "remaining": len(assignable) - ptr if ptr < len(assignable) else 0}


@router.delete("/projects/{project_id}/members/{user_id}")
def remove_project_member(
    project_id: int,
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove a member from a project and delete their (not-yet-reviewed) tasks."""
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.created_by != current_user.id and current_user.role.value not in ("admin", "super_admin", "project_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    # Delete this annotator's tasks for the project (and any review records).
    task_ids = [t[0] for t in db.query(AnnotationTask.id).filter(
        AnnotationTask.project_id == project_id,
        AnnotationTask.annotator_id == user_id,
    ).all()]
    if task_ids:
        db.query(ReviewRecord).filter(ReviewRecord.task_id.in_(task_ids)).delete(synchronize_session=False)
        db.query(AnnotationTask).filter(AnnotationTask.id.in_(task_ids)).delete(synchronize_session=False)

    db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == user_id,
    ).delete(synchronize_session=False)

    # Recompute counts from actual DB state
    project.total_count = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.project_id == project_id
    ).scalar() or 0
    project.progress_count = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.project_id == project_id,
        AnnotationTask.status == AnnotationTaskStatus.REVIEWED,
    ).scalar() or 0
    db.commit()
    return {"message": "已将该成员移出任务", "removed_tasks": len(task_ids)}


@router.delete("/projects/{project_id}/reviewers/{user_id}")
def remove_reviewer(
    project_id: int,
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Unassign a user from quality-check duty: clear reviewer_id on their not-yet
    qc-passed tasks. Annotation tasks (annotator_id) are untouched, so removing
    someone from the 质检 section never erases their 标注 work."""
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.created_by != current_user.id and current_user.role.value not in ("admin", "super_admin", "project_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    cleared = db.query(AnnotationTask).filter(
        AnnotationTask.project_id == project_id,
        AnnotationTask.reviewer_id == user_id,
        AnnotationTask.status.in_([
            AnnotationTaskStatus.PENDING,
            AnnotationTaskStatus.ANNOTATING,
            AnnotationTaskStatus.SUBMITTED,
        ]),
    ).update({AnnotationTask.reviewer_id: None}, synchronize_session="fetch")
    db.commit()
    return {"message": "已取消该成员的质检分配", "cleared": cleared}


@router.get("/projects/{project_id}/assignment-summary")
def assignment_summary(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Per-user annotation/review aggregates for the assign UI, derived from
    actual tasks (so a person can appear as BOTH an annotator and a reviewer).
    Also returns project-level pipeline counts."""
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.created_by != current_user.id and current_user.role.value not in ("admin", "super_admin", "project_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    tasks = db.query(
        AnnotationTask.annotator_id,
        AnnotationTask.reviewer_id,
        AnnotationTask.status,
    ).filter(AnnotationTask.project_id == project_id).all()

    _SUBMITTED_PLUS = (
        AnnotationTaskStatus.SUBMITTED,
        AnnotationTaskStatus.QC_PASSED,
        AnnotationTaskStatus.REVIEWED,
    )
    annotators, reviewers = {}, {}
    submitted_awaiting_qc = qc_passed_awaiting_audit = reviewed = no_reviewer = 0
    for annotator_id, reviewer_id, st in tasks:
        a = annotators.setdefault(annotator_id, {"user_id": annotator_id, "assigned": 0, "submitted_plus": 0, "reviewed": 0})
        a["assigned"] += 1
        if st in _SUBMITTED_PLUS:
            a["submitted_plus"] += 1
        if st == AnnotationTaskStatus.REVIEWED:
            a["reviewed"] += 1
        if reviewer_id is not None:
            r = reviewers.setdefault(reviewer_id, {"user_id": reviewer_id, "assigned": 0, "qc_done": 0})
            r["assigned"] += 1
            if st in (AnnotationTaskStatus.QC_PASSED, AnnotationTaskStatus.REVIEWED):
                r["qc_done"] += 1
        if reviewer_id is None and st != AnnotationTaskStatus.REVIEWED:
            no_reviewer += 1
        if st == AnnotationTaskStatus.SUBMITTED and reviewer_id is None:
            submitted_awaiting_qc += 1
        if st == AnnotationTaskStatus.QC_PASSED:
            qc_passed_awaiting_audit += 1
        if st == AnnotationTaskStatus.REVIEWED:
            reviewed += 1

    dataset_samples = db.query(sa_func.count(DatasetSample.id)).filter(
        DatasetSample.dataset_id == project.dataset_id
    ).scalar() or 0
    total_tasks = len(tasks)

    return {
        "dataset_samples": dataset_samples,
        "total_tasks": total_tasks,
        "unassigned_anno": max(0, dataset_samples - total_tasks),
        "qc_assignable": no_reviewer,  # tasks without reviewer_id (pool for QC assignment)
        "submitted_awaiting_qc": submitted_awaiting_qc,
        "qc_passed_awaiting_audit": qc_passed_awaiting_audit,
        "reviewed": reviewed,
        "annotators": list(annotators.values()),
        "reviewers": list(reviewers.values()),
    }


@router.get("/workspace/queue")
def get_workspace_queue(
    project_id: Optional[int] = None,
    batch: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Include ALL statuses so done items appear at the end (not removed).
    base = db.query(AnnotationTask).filter(
        AnnotationTask.annotator_id == current_user.id,
    )
    if project_id:
        base = base.filter(AnnotationTask.project_id == project_id)

    # Batch filter: restrict to tasks in a specific batch
    if batch is not None and project_id:
        proj = db.query(AnnotationProject).filter(AnnotationProject.id == int(project_id)).first()
        if proj:
            bmap = _task_batch_map(db, int(project_id), _batch_size(proj))
            batch_ids = [tid for tid, bn in bmap.items() if bn == batch]
            if batch_ids:
                base = base.filter(AnnotationTask.id.in_(batch_ids))
            else:
                base = base.filter(AnnotationTask.id == -1)  # empty

    total = base.count()

    # Order: active tasks first (rejected→pending→annotating), done at end
    status_order = case(
        (AnnotationTask.status == AnnotationTaskStatus.REJECTED, 0),
        (AnnotationTask.status == AnnotationTaskStatus.PENDING, 1),
        (AnnotationTask.status == AnnotationTaskStatus.ANNOTATING, 2),
        (AnnotationTask.status == AnnotationTaskStatus.SUBMITTED, 3),
        (AnnotationTask.status == AnnotationTaskStatus.QC_PASSED, 4),
        (AnnotationTask.status == AnnotationTaskStatus.REVIEWED, 5),
        else_=6,
    )
    query = base.options(
        joinedload(AnnotationTask.sample),
        joinedload(AnnotationTask.project),
    ).order_by(status_order, AnnotationTask.id)

    tasks = query.offset(skip).limit(limit).all()

    # Batch map for the project (computed once)
    bmap = {}
    if project_id:
        proj = db.query(AnnotationProject).filter(AnnotationProject.id == int(project_id)).first()
        if proj:
            bmap = _task_batch_map(db, int(project_id), _batch_size(proj))

    queue_items = []
    for task in tasks:
        sample = task.sample
        project = task.project
        modality, method = derive_modality_method(project) if project else ("text", "handwrite")
        config = (project.config if project and project.config else {}) or {}
        sv = task.status.value if task.status else "pending"

        item = {
            "task_id": task.id,
            "sample_id": task.sample_id,
            "sample_data": sample.raw_data if sample else {},
            "modality": modality,
            "annotation_method": method,
            "config": config,
            "rules": config.get("rules") or (project.description if project else None),
            "ai_assist": bool(project.ai_assist) if project else False,
            "annotation_result": task.annotation_result or None,
            "draft": task.draft,
            "ai_suggestion": task.ai_suggestion,
            "status": sv,
            "is_done": sv in _DONE_STATUSES,
            "batch_number": bmap.get(task.id),
        }
        # If rejected, include the rejection comment so annotator knows what to fix
        if task.status == AnnotationTaskStatus.REJECTED:
            last_review = db.query(ReviewRecord).filter(
                ReviewRecord.task_id == task.id,
                ReviewRecord.result == "reject",
            ).order_by(ReviewRecord.reviewed_at.desc()).first()
            item["reject_comment"] = last_review.comment if last_review else None
        queue_items.append(item)

    # Personal stats for this project: how many have I submitted vs how many assigned to me.
    my_stats = None
    if project_id:
        my_total = db.query(sa_func.count(AnnotationTask.id)).filter(
            AnnotationTask.annotator_id == current_user.id,
            AnnotationTask.project_id == int(project_id),
        ).scalar() or 0
        my_done = db.query(sa_func.count(AnnotationTask.id)).filter(
            AnnotationTask.annotator_id == current_user.id,
            AnnotationTask.project_id == int(project_id),
            AnnotationTask.status.in_([
                AnnotationTaskStatus.SUBMITTED,
                AnnotationTaskStatus.QC_PASSED,
                AnnotationTaskStatus.REVIEWED,
            ]),
        ).scalar() or 0
        my_stats = {"my_total": my_total, "my_done": my_done}

    # Batch overview for the project
    batches = []
    if project_id and proj:
        batches = _batch_statuses(db, int(project_id), proj)

    return {"items": queue_items, "total": total, "skip": skip, "limit": limit, "my_stats": my_stats, "batches": batches}


@router.post("/workspace/submit")
def submit_annotation(
    submit_data: AnnotationSubmit,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    task = db.query(AnnotationTask).filter(
        AnnotationTask.id == submit_data.task_id,
        AnnotationTask.annotator_id == current_user.id
    ).first()

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found or not assigned to you"
        )

    allowed_statuses = {
        AnnotationTaskStatus.PENDING,
        AnnotationTaskStatus.ANNOTATING,
        AnnotationTaskStatus.REJECTED,
    }
    if task.status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot submit task in '{task.status.value}' status"
        )

    task.annotation_result = submit_data.annotation_result
    task.draft = None  # clear draft once submitted
    task.status = AnnotationTaskStatus.SUBMITTED
    task.submitted_at = datetime.utcnow()

    db.commit()
    db.refresh(task)

    return {"message": "Annotation submitted successfully", "task_id": task.id}


@router.post("/workspace/draft")
def save_draft(
    draft_data: DraftSave,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Auto-save unsubmitted work so switching items keeps the draft (草稿)."""
    task = db.query(AnnotationTask).filter(
        AnnotationTask.id == draft_data.task_id,
        AnnotationTask.annotator_id == current_user.id
    ).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found or not assigned to you")

    task.draft = draft_data.draft
    if task.status == AnnotationTaskStatus.PENDING:
        task.status = AnnotationTaskStatus.ANNOTATING
    db.commit()
    return {"message": "Draft saved", "task_id": task.id}


def _heuristic_suggestion(task: AnnotationTask, project: AnnotationProject) -> dict:
    """Rule-based placeholder AI suggestion (是否AI辅助).

    No model is wired yet — this returns a sensible starting point derived from
    the sample, config and method. The frontend interprets it per method and the
    annotator adopts/edits. Reserved for a real model behind the same interface.
    """
    # TODO: 接真实模型 — swap this body for a model call returning the same shape.
    modality, method = derive_modality_method(project)
    config = (project.config or {}) if project else {}
    sample = task.sample.raw_data if task.sample else {}
    field_map = config.get("field_mapping") or {}

    if method == "handwrite":
        # Echo the mapped answer / first text-ish field as the editable baseline.
        ans_key = field_map.get("answer1") or field_map.get("answer")
        text = ""
        if ans_key and ans_key in sample:
            text = sample.get(ans_key)
        else:
            for v in sample.values():
                if isinstance(v, str) and v.strip():
                    text = v
                    break
        return {"text": text}

    if method == "label":
        labels = config.get("labels") or []
        first = labels[0] if labels else None
        name = first.get("name") if isinstance(first, dict) else first
        return {"labels": [name] if name else []}

    if method == "score":
        dims = config.get("dimensions") or []
        scale = config.get("scale") or []
        mid = scale[len(scale) // 2] if scale else None
        mid_val = mid.get("label") if isinstance(mid, dict) else mid
        return {"scores": {(d.get("name") if isinstance(d, dict) else d): mid_val for d in dims}}

    if method == "rank":
        return {"order": [], "best": None}

    # box / frame / 3d — AI pre-labelling is a placeholder for now.
    return {"boxes": [], "message": "AI 预标注暂为占位，请人工标注"}


@router.post("/workspace/ai-suggest")
def ai_suggest(
    req: AISuggestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    task = db.query(AnnotationTask).options(
        joinedload(AnnotationTask.sample),
        joinedload(AnnotationTask.project),
    ).filter(
        AnnotationTask.id == req.task_id,
        AnnotationTask.annotator_id == current_user.id
    ).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found or not assigned to you")

    project = task.project
    if not (project and project.ai_assist):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该项目未开启 AI 辅助")

    suggestion = _heuristic_suggestion(task, project)
    task.ai_suggestion = suggestion
    db.commit()
    return {"suggestion": suggestion, "simulated": True}


# ──────────────────────── 质检 (Quality Check) ────────────────────────
# 标注提交后进入质检。质检通过 → QC_PASSED（待审核），打回 → REJECTED。
# 授权基于任务（_can_qc），所以"被指派做质检的标注员"也能质检。

@router.get("/review/queue")
def get_review_queue(
    project_id: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """质检队列（分页）：显示当前用户能质检的任务，SUBMITTED在前，QC_PASSED在后。"""
    # Include SUBMITTED (can QC) and QC_PASSED (already QC'd, read-only at end)
    base = db.query(AnnotationTask).filter(
        AnnotationTask.status.in_([AnnotationTaskStatus.SUBMITTED, AnnotationTaskStatus.QC_PASSED]),
        AnnotationTask.reviewer_id == current_user.id,
    )

    if current_user.role.value in _MANAGER_ROLES:
        # Managers can see all tasks, not just their own
        base = db.query(AnnotationTask).filter(
            AnnotationTask.status.in_([AnnotationTaskStatus.SUBMITTED, AnnotationTaskStatus.QC_PASSED]),
        )
    else:
        created_ids = [
            r[0] for r in db.query(AnnotationProject.id).filter(
                AnnotationProject.created_by == current_user.id
            ).all()
        ]
        cond = (AnnotationTask.reviewer_id == current_user.id)
        if created_ids:
            cond = cond | (AnnotationTask.project_id.in_(created_ids))
        if current_user.role.value == "reviewer":
            cond = cond | (AnnotationTask.reviewer_id.is_(None))
        base = db.query(AnnotationTask).filter(
            AnnotationTask.status.in_([AnnotationTaskStatus.SUBMITTED, AnnotationTaskStatus.QC_PASSED]),
            cond,
        )

    if project_id:
        base = base.filter(AnnotationTask.project_id == int(project_id))

    total = base.count()

    # Order: SUBMITTED first (can QC), then QC_PASSED (done)
    status_order = case(
        (AnnotationTask.status == AnnotationTaskStatus.SUBMITTED, 0),
        (AnnotationTask.status == AnnotationTaskStatus.QC_PASSED, 1),
        else_=2,
    )
    query = base.options(
        joinedload(AnnotationTask.sample),
        joinedload(AnnotationTask.annotator),
    ).order_by(status_order, AnnotationTask.id)

    tasks = query.offset(skip).limit(limit).all()

    review_items = []
    for task in tasks:
        sample = task.sample
        annotator = task.annotator
        sv = task.status.value if task.status else "submitted"

        review_items.append({
            "task_id": task.id,
            "sample_id": task.sample_id,
            "sample_data": sample.raw_data if sample else {},
            "annotation_result": task.annotation_result,
            "annotator_id": task.annotator_id,
            "annotator_name": annotator.username if annotator else "Unknown",
            "reviewer_id": task.reviewer_id,
            "submitted_at": task.submitted_at,
            "status": sv,
            "is_done": sv != "submitted",
        })

    return {"items": review_items, "total": total, "skip": skip, "limit": limit}


@router.post("/review/{task_id}/pass")
def review_pass(
    task_id: int,
    review_data: Optional[AnnotationReview] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """质检通过：SUBMITTED → QC_PASSED（待创建者审核，尚未计入进度/导出）。"""
    task = db.query(AnnotationTask).filter(AnnotationTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    project = db.query(AnnotationProject).filter(AnnotationProject.id == task.project_id).first()
    if not _can_qc(current_user, project, task):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权质检该任务")
    if task.status != AnnotationTaskStatus.SUBMITTED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="标注未完成或状态不符，无法质检")

    task.status = AnnotationTaskStatus.QC_PASSED
    task.reviewer_id = current_user.id

    db.add(ReviewRecord(
        task_id=task_id, reviewer_id=current_user.id,
        review_stage="qc", result="pass",
        comment=review_data.comment if review_data else None,
    ))
    db.commit()
    return {"message": "质检通过，待审核", "task_id": task_id}


@router.post("/review/{task_id}/reject")
def review_reject(
    task_id: int,
    review_data: AnnotationReview,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """质检打回：SUBMITTED → REJECTED（退回标注员修改）。"""
    task = db.query(AnnotationTask).filter(AnnotationTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    project = db.query(AnnotationProject).filter(AnnotationProject.id == task.project_id).first()
    if not _can_qc(current_user, project, task):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权质检该任务")
    if task.status != AnnotationTaskStatus.SUBMITTED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="标注未完成或状态不符，无法质检")

    task.status = AnnotationTaskStatus.REJECTED
    task.reviewer_id = current_user.id

    db.add(ReviewRecord(
        task_id=task_id, reviewer_id=current_user.id,
        review_stage="qc", result="reject",
        comment=review_data.comment,
    ))
    db.commit()
    return {"message": "已打回标注员", "task_id": task_id}


# ──────────────────────── 审核 (Audit, creator-only) ────────────────────────
# 质检通过后进入审核。审核通过 → REVIEWED（终态，计入进度/置 completed/可导出）；
# 打回 → REJECTED（退回标注员）。

@router.post("/audit/{task_id}/pass")
def audit_pass(
    task_id: int,
    review_data: Optional[AnnotationReview] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    task = db.query(AnnotationTask).filter(AnnotationTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    project = db.query(AnnotationProject).filter(AnnotationProject.id == task.project_id).first()
    if not _can_audit(current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权审核该任务（仅项目创建者）")
    if task.status != AnnotationTaskStatus.QC_PASSED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="质检未通过或状态不符，无法审核")

    task.status = AnnotationTaskStatus.REVIEWED
    task.reviewed_at = datetime.utcnow()
    if task.sample:
        task.sample.annotation_status = "completed"

    # Atomic increment to avoid lost-update race under concurrency
    db.query(AnnotationProject).filter(
        AnnotationProject.id == task.project_id
    ).update(
        {AnnotationProject.progress_count: sa_func.coalesce(AnnotationProject.progress_count, 0) + 1},
        synchronize_session="fetch",
    )

    db.add(ReviewRecord(
        task_id=task_id, reviewer_id=current_user.id,
        review_stage="audit", result="pass",
        comment=review_data.comment if review_data else None,
    ))
    db.flush()
    # 全部审核通过 → 项目标记为已完成（与批次审核保持一致）
    db.refresh(project)
    if (project.progress_count or 0) >= (project.total_count or 0) and (project.total_count or 0) > 0:
        project.status = ProjectStatus.COMPLETED
    db.commit()
    return {"message": "审核通过，任务完成", "task_id": task_id}


@router.post("/audit/{task_id}/reject")
def audit_reject(
    task_id: int,
    review_data: AnnotationReview,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    task = db.query(AnnotationTask).filter(AnnotationTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    project = db.query(AnnotationProject).filter(AnnotationProject.id == task.project_id).first()
    if not _can_audit(current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权审核该任务（仅项目创建者）")
    if task.status != AnnotationTaskStatus.QC_PASSED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="质检未通过或状态不符，无法审核")

    task.status = AnnotationTaskStatus.REJECTED
    db.add(ReviewRecord(
        task_id=task_id, reviewer_id=current_user.id,
        review_stage="audit", result="reject",
        comment=review_data.comment,
    ))
    db.commit()
    return {"message": "审核打回，已退回标注员", "task_id": task_id}


# ──────────────────────── 审核队列 (Audit Queue, batch-gated) ────────────────────────

@router.get("/audit/queue")
def get_audit_queue(
    project_id: Optional[int] = None,
    batch_number: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """审核队列：仅返回 QC 已确认批次中的任务，支持按批次筛选。"""
    if not project_id:
        return {"items": [], "batches": []}

    project = db.query(AnnotationProject).filter(AnnotationProject.id == int(project_id)).first()
    if not project:
        return {"items": [], "batches": []}
    if not _can_audit(current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权审核")

    cfg = (project.config or {})
    qc_confirmed = set(cfg.get("qc_confirmed_batches") or [])
    audit_passed = set(cfg.get("audit_passed_batches") or [])
    bs = _batch_size(project)
    bmap = _task_batch_map(db, int(project_id), bs)

    # Only tasks in QC-confirmed batches (that haven't been audit-passed yet)
    ready_batches = qc_confirmed - audit_passed
    if batch_number is not None:
        ready_batches = {batch_number} & qc_confirmed  # allow viewing confirmed batches

    # Get task IDs in the ready batches
    batch_task_ids = [tid for tid, bn in bmap.items() if bn in ready_batches]
    if not batch_task_ids:
        return {"items": [], "batches": _batch_statuses(db, int(project_id), project)}

    tasks = db.query(AnnotationTask).options(
        joinedload(AnnotationTask.sample),
        joinedload(AnnotationTask.annotator),
    ).filter(
        AnnotationTask.id.in_(batch_task_ids),
    ).order_by(AnnotationTask.id).limit(limit).all()

    items = []
    for task in tasks:
        qc_rec = db.query(ReviewRecord).filter(
            ReviewRecord.task_id == task.id, ReviewRecord.review_stage == "qc",
        ).order_by(ReviewRecord.reviewed_at.desc()).first()
        items.append({
            "task_id": task.id, "sample_id": task.sample_id,
            "sample_data": task.sample.raw_data if task.sample else {},
            "annotation_result": task.annotation_result,
            "annotator_id": task.annotator_id,
            "annotator_name": task.annotator.username if task.annotator else "Unknown",
            "reviewer_id": task.reviewer_id,
            "batch_number": bmap.get(task.id),
            "status": task.status.value if task.status else None,
            "qc_result": qc_rec.result if qc_rec else None,
            "qc_comment": qc_rec.comment if qc_rec else None,
        })
    return {"items": items, "batches": _batch_statuses(db, int(project_id), project)}


# ──────────────────────── QC 汇总 + 确认 ────────────────────────

@router.get("/projects/{project_id}/qc-summary")
def qc_summary(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """返回项目每个批次的质检统计，用于质检汇总面板。"""
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    batches = _batch_statuses(db, project_id, project)
    # Enrich with sampled-QC stats per batch
    bs = _batch_size(project)
    bmap = _task_batch_map(db, project_id, bs)

    tasks = db.query(
        AnnotationTask.id, AnnotationTask.status, AnnotationTask.reviewer_id,
    ).filter(AnnotationTask.project_id == project_id).all()

    qc_stats = {}  # batch -> {sampled, passed, rejected, pending}
    for tid, st, rev_id in tasks:
        bn = bmap.get(tid)
        if bn is None or rev_id is None:
            continue
        s = qc_stats.setdefault(bn, {"sampled": 0, "passed": 0, "rejected": 0, "pending_qc": 0})
        s["sampled"] += 1
        sv = st.value if hasattr(st, "value") else st
        if sv == "qc_passed" or sv == "reviewed":
            s["passed"] += 1
        elif sv == "rejected":
            s["rejected"] += 1
        elif sv == "submitted":
            s["pending_qc"] += 1

    for b in batches:
        qs = qc_stats.get(b["batch_number"], {})
        b["qc_sampled"] = qs.get("sampled", 0)
        b["qc_passed_count"] = qs.get("passed", 0)
        b["qc_rejected_count"] = qs.get("rejected", 0)
        b["qc_pending"] = qs.get("pending_qc", 0)
        b["qc_all_done"] = (qs.get("pending_qc", 0) == 0 and qs.get("sampled", 0) > 0)
    return {"batches": batches, "batch_size": bs}


@router.post("/projects/{project_id}/qc-confirm")
def qc_confirm(
    project_id: int,
    body: BatchConfirm,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """质检手动确认：确认某批次整体通过或打回重标。"""
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if not _can_qc(current_user, project, AnnotationTask()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权操作")

    cfg = dict(project.config or {})
    confirmed = list(cfg.get("qc_confirmed_batches") or [])

    if body.action == "pass":
        if body.batch_number not in confirmed:
            confirmed.append(body.batch_number)
        cfg["qc_confirmed_batches"] = confirmed
        project.config = cfg
        db.commit()
        return {"message": f"批次 {body.batch_number} 质检已确认通过", "batch_number": body.batch_number}
    elif body.action == "reject":
        # Send all rejected items in this batch back to annotator
        # (they already have REJECTED status from per-item QC, but ensure it)
        bs = _batch_size(project)
        bmap = _task_batch_map(db, project_id, bs)
        batch_task_ids = [tid for tid, bn in bmap.items() if bn == body.batch_number]
        if batch_task_ids:
            # Only touch tasks that failed QC (REJECTED status) — leave passed ones alone
            db.query(AnnotationTask).filter(
                AnnotationTask.id.in_(batch_task_ids),
                AnnotationTask.status == AnnotationTaskStatus.REJECTED,
            ).update({AnnotationTask.status: AnnotationTaskStatus.REJECTED}, synchronize_session="fetch")
        db.commit()
        return {"message": f"批次 {body.batch_number} 已打回重标", "batch_number": body.batch_number}
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="action must be 'pass' or 'reject'")


@router.post("/projects/{project_id}/audit-confirm")
def audit_confirm(
    project_id: int,
    body: BatchConfirm,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """审核批次决策（基于全部数据审核）。三种结果，把任务交还给相应角色：
      - pass            → 整批通过：所有 task → REVIEWED（计入进度 / 可导出）
      - reject_annotate → 不通过并重新标注：整批退回标注员（REJECTED），通知标注员+质检员
      - reject_qc       → 不通过并重新质检：已质检通过的 task 退回质检（→ SUBMITTED，保留质检员），通知质检员
    兼容旧值 ``reject`` == ``reject_annotate``。
    """
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if not _can_audit(current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权审核")

    cfg = dict(project.config or {})
    qc_confirmed = set(cfg.get("qc_confirmed_batches") or [])
    if body.batch_number not in qc_confirmed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该批次质检未确认，不能审核")

    bs = _batch_size(project)
    bmap = _task_batch_map(db, project_id, bs)
    batch_task_ids = [tid for tid, bn in bmap.items() if bn == body.batch_number]
    # Tasks in this batch with their roles, used for notifications + state changes.
    batch_tasks = db.query(AnnotationTask).filter(
        AnnotationTask.id.in_(batch_task_ids)
    ).all() if batch_task_ids else []
    proj_link = f"/pages/annotation/my-tasks.html"
    action = body.action

    if action == "pass":
        # Mark all tasks in this batch as REVIEWED
        updated = db.query(AnnotationTask).filter(
            AnnotationTask.id.in_(batch_task_ids),
            AnnotationTask.status != AnnotationTaskStatus.REVIEWED,
        ).update({
            AnnotationTask.status: AnnotationTaskStatus.REVIEWED,
            AnnotationTask.reviewed_at: datetime.utcnow(),
        }, synchronize_session="fetch")

        # Update sample annotation_status and project progress
        for tid in batch_task_ids:
            task = db.query(AnnotationTask).filter(AnnotationTask.id == tid).first()
            if task and task.sample:
                task.sample.annotation_status = "completed"
        project.progress_count = (project.progress_count or 0) + updated

        passed = list(cfg.get("audit_passed_batches") or [])
        if body.batch_number not in passed:
            passed.append(body.batch_number)
        cfg["audit_passed_batches"] = passed
        project.config = cfg
        # 全部审核通过 → 项目标记为已完成
        if (project.progress_count or 0) >= (project.total_count or 0) and (project.total_count or 0) > 0:
            project.status = ProjectStatus.COMPLETED

        db.add(ReviewRecord(
            task_id=batch_task_ids[0] if batch_task_ids else 0,
            reviewer_id=current_user.id,
            review_stage="audit", result="pass",
            comment=body.comment or f"批次{body.batch_number}审核通过",
        ))
        _notify(
            db, {t.annotator_id for t in batch_tasks},
            title=f"标注审核通过：{project.name}",
            content=f"项目「{project.name}」批次 {body.batch_number} 已审核通过，数据已纳入成果。",
            link=proj_link, notif_type="success",
        )
        db.commit()
        return {"message": f"批次 {body.batch_number} 审核通过", "updated": updated}

    elif action in ("reject_annotate", "reject"):
        # 不通过并重新标注：整批退回标注员（在已标注内容上修改）
        db.query(AnnotationTask).filter(
            AnnotationTask.id.in_(batch_task_ids),
            AnnotationTask.status != AnnotationTaskStatus.REVIEWED,
        ).update({AnnotationTask.status: AnnotationTaskStatus.REJECTED}, synchronize_session="fetch")

        reason = body.comment or f"批次{body.batch_number}审核打回，请重新标注"
        for t in batch_tasks:
            db.add(ReviewRecord(
                task_id=t.id, reviewer_id=current_user.id,
                review_stage="audit", result="reject", comment=reason,
            ))

        qc_list = list(qc_confirmed)
        if body.batch_number in qc_list:
            qc_list.remove(body.batch_number)
        cfg["qc_confirmed_batches"] = qc_list
        rejected = list(cfg.get("audit_rejected_batches") or [])
        if body.batch_number not in rejected:
            rejected.append(body.batch_number)
        cfg["audit_rejected_batches"] = rejected
        project.config = cfg

        # 通知标注员 + 质检员
        _notify(
            db, {t.annotator_id for t in batch_tasks},
            title=f"审核打回·需重新标注：{project.name}",
            content=f"项目「{project.name}」批次 {body.batch_number} 审核未通过，请在原标注基础上重新修改。原因：{reason}",
            link=proj_link, notif_type="warning",
        )
        _notify(
            db, {t.reviewer_id for t in batch_tasks if t.reviewer_id},
            title=f"审核打回·将重新质检：{project.name}",
            content=f"项目「{project.name}」批次 {body.batch_number} 审核未通过并退回标注，标注员修改后需重新质检。",
            link=proj_link, notif_type="info",
        )
        db.commit()
        return {"message": f"批次 {body.batch_number} 已打回重标", "batch_number": body.batch_number}

    elif action == "reject_qc":
        # 不通过并重新质检：已质检通过的条目退回质检（在已质检内容上调整）
        reqc = db.query(AnnotationTask).filter(
            AnnotationTask.id.in_(batch_task_ids),
            AnnotationTask.status == AnnotationTaskStatus.QC_PASSED,
        ).update({AnnotationTask.status: AnnotationTaskStatus.SUBMITTED}, synchronize_session="fetch")

        reason = body.comment or f"批次{body.batch_number}审核打回，请重新质检"
        for t in batch_tasks:
            if t.reviewer_id:
                db.add(ReviewRecord(
                    task_id=t.id, reviewer_id=current_user.id,
                    review_stage="audit", result="reject", comment=reason,
                ))

        qc_list = list(qc_confirmed)
        if body.batch_number in qc_list:
            qc_list.remove(body.batch_number)
        cfg["qc_confirmed_batches"] = qc_list
        rejected = list(cfg.get("audit_rejected_batches") or [])
        if body.batch_number not in rejected:
            rejected.append(body.batch_number)
        cfg["audit_rejected_batches"] = rejected
        project.config = cfg

        # 仅通知质检员
        _notify(
            db, {t.reviewer_id for t in batch_tasks if t.reviewer_id},
            title=f"审核打回·需重新质检：{project.name}",
            content=f"项目「{project.name}」批次 {body.batch_number} 审核未通过，请在原质检结论基础上重新质检。原因：{reason}",
            link=proj_link, notif_type="warning",
        )
        db.commit()
        return {"message": f"批次 {body.batch_number} 已打回重质检", "batch_number": body.batch_number, "requeued": reqc}
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="action must be 'pass' | 'reject_annotate' | 'reject_qc'")


# ──────────────────────── 项目成果详情 / 导出预览 ────────────────────────

@router.get("/projects/{project_id}/results")
def project_results(
    project_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(12, ge=1, le=200),
    only_reviewed: bool = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """标注成果详情 + 导出预览所需的聚合数据：项目信息、流水线统计、标注员/质检员贡献、
    字段结构，以及（默认审核通过的）逐条标注结果。供 task-detail.html 与 export.html 使用。"""
    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if not _can_view_project(db, current_user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权查看该项目")

    modality, method = derive_modality_method(project)
    dataset = db.query(Dataset).filter(Dataset.id == project.dataset_id).first()

    # ── 统计：状态计数 + 抽检数 ──
    counts = _status_counts_for_projects(db, [project_id]).get(project_id, {})
    stage = _compute_stage(counts, project)

    # ── 标注员 / 质检员贡献（带用户名） ──
    rows = db.query(
        AnnotationTask.annotator_id, AnnotationTask.reviewer_id, AnnotationTask.status,
    ).filter(AnnotationTask.project_id == project_id).all()
    annotators, reviewers = {}, {}
    qc_sampled = qc_passed = 0
    for ann_id, rev_id, st in rows:
        sv = st.value if hasattr(st, "value") else st
        a = annotators.setdefault(ann_id, {"user_id": ann_id, "assigned": 0, "reviewed": 0})
        a["assigned"] += 1
        if sv == "reviewed":
            a["reviewed"] += 1
        if rev_id is not None:
            r = reviewers.setdefault(rev_id, {"user_id": rev_id, "sampled": 0, "qc_done": 0})
            r["sampled"] += 1
            qc_sampled += 1
            if sv in ("qc_passed", "reviewed"):
                r["qc_done"] += 1
                qc_passed += 1

    uid_set = set(annotators) | set(reviewers)
    names = {}
    if uid_set:
        for u in db.query(User.id, User.username).filter(User.id.in_(uid_set)).all():
            names[u.id] = u.username
    for d in annotators.values():
        d["name"] = names.get(d["user_id"], f"#{d['user_id']}")
    for d in reviewers.values():
        d["name"] = names.get(d["user_id"], f"#{d['user_id']}")

    # ── 逐条结果（默认仅审核通过） ──
    q = db.query(AnnotationTask).options(
        joinedload(AnnotationTask.sample),
        joinedload(AnnotationTask.annotator),
    ).filter(AnnotationTask.project_id == project_id)
    if only_reviewed:
        q = q.filter(AnnotationTask.status == AnnotationTaskStatus.REVIEWED)
    total_items = q.count()
    tasks = q.order_by(AnnotationTask.id).offset(skip).limit(limit).all()

    items, fields = [], []
    seen_fields = set()
    for task in tasks:
        sd = task.sample.raw_data if task.sample and isinstance(task.sample.raw_data, dict) else {}
        for k in sd.keys():
            if k not in seen_fields and k not in ("url", "type"):
                seen_fields.add(k)
                fields.append(k)
        items.append({
            "task_id": task.id,
            "sample_id": task.sample_id,
            "sample_data": sd,
            "annotation_result": task.annotation_result or {},
            "annotator_id": task.annotator_id,
            "annotator_name": task.annotator.username if task.annotator else f"#{task.annotator_id}",
            "status": task.status.value if task.status else None,
            "reviewed_at": task.reviewed_at,
        })

    return {
        "project": {
            "id": project.id, "name": project.name, "description": project.description,
            "modality": modality, "annotation_method": method,
            "status": project.status.value if project.status else None,
            "progress_count": project.progress_count or 0,
            "total_count": project.total_count or 0,
            "dataset_id": project.dataset_id,
            "dataset_name": dataset.name if dataset else None,
            "ai_assist": bool(project.ai_assist),
            "created_at": project.created_at,
            "config": {
                "rules": (project.config or {}).get("rules"),
                "batch_size": (project.config or {}).get("batch_size"),
                "export_note": (project.config or {}).get("export_note", True),
                "field_labels": (project.config or {}).get("field_labels") or {},
            },
        },
        "stage": stage,
        "stats": {
            "total": counts.get("total", 0),
            "pending": counts.get("pending", 0) + counts.get("annotating", 0),
            "rejected": counts.get("rejected", 0),
            "submitted": counts.get("submitted", 0),
            "qc_passed": counts.get("qc_passed", 0),
            "reviewed": counts.get("reviewed", 0),
            "qc_sampled": qc_sampled,
            "qc_passed_count": qc_passed,
            "qc_pass_rate": round(qc_passed / qc_sampled * 100, 1) if qc_sampled else None,
            "annotators": sorted(annotators.values(), key=lambda x: -x["assigned"]),
            "reviewers": sorted(reviewers.values(), key=lambda x: -x["sampled"]),
        },
        "fields": fields,
        "items": items,
        "total_items": total_items,
        "skip": skip,
        "limit": limit,
    }


# ──────────────────────── 我的任务 (按项目聚合) ────────────────────────

@router.get("/my-tasks")
def my_tasks(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """当前用户的三段式任务视图，按项目聚合。每桶返回项目级摘要（一行一个项目），
    前端点进项目后再调 review/queue 或 audit/queue 拉取具体条目。"""
    uid = current_user.id

    # ── 待标注：我是标注员的所有任务，按项目聚合 ──
    anno_rows = db.query(
        AnnotationTask.project_id, AnnotationTask.status,
    ).filter(AnnotationTask.annotator_id == uid).all()

    anno_by_proj = {}
    for project_id, st in anno_rows:
        p = anno_by_proj.setdefault(project_id, {
            "project_id": project_id, "total": 0,
            "pending": 0, "annotating": 0, "rejected": 0, "submitted_plus": 0,
        })
        p["total"] += 1
        sv = st.value if hasattr(st, "value") else st
        if sv in ("pending", "annotating", "rejected"):
            p[sv] += 1
        else:
            p["submitted_plus"] += 1

    # Enrich with project names and compute todo
    if anno_by_proj:
        projs = {p.id: p for p in db.query(AnnotationProject).filter(
            AnnotationProject.id.in_(anno_by_proj.keys())
        ).all()}
        for pid, d in anno_by_proj.items():
            proj = projs.get(pid)
            d["project_name"] = proj.name if proj else f"#{pid}"
            d["todo"] = d["pending"] + d["annotating"] + d["rejected"]

    # Include ALL projects (even todo==0 = all done, shown with 100% for viewing)
    annotate = list(anno_by_proj.values())
    annotate.sort(key=lambda x: (0 if x["todo"] > 0 else 1, -x["rejected"], -x["todo"]))
    total_anno_todo = sum(p["todo"] for p in annotate)

    # ── 质检：我被指派为质检员的任务，按项目聚合 ──
    qc_rows = db.query(
        AnnotationTask.project_id, AnnotationTask.status,
    ).filter(AnnotationTask.reviewer_id == uid).all()

    qc_by_proj = {}
    for project_id, st in qc_rows:
        p = qc_by_proj.setdefault(project_id, {
            "project_id": project_id, "total": 0,
            "startable": 0, "qc_done": 0, "waiting": 0,
        })
        p["total"] += 1
        sv = st.value if hasattr(st, "value") else st
        if sv == "submitted":
            p["startable"] += 1
        elif sv in ("qc_passed", "reviewed"):
            p["qc_done"] += 1
        else:
            p["waiting"] += 1

    if qc_by_proj:
        projs = {p.id: p for p in db.query(AnnotationProject).filter(
            AnnotationProject.id.in_(qc_by_proj.keys())
        ).all()}
        for pid, d in qc_by_proj.items():
            proj = projs.get(pid)
            d["project_name"] = proj.name if proj else f"#{pid}"

    qc = list(qc_by_proj.values())
    qc.sort(key=lambda x: -x["startable"])
    total_qc_startable = sum(p["startable"] for p in qc)

    # ── 审核：我创建的项目里，已进入提交流程的任务，按项目聚合 ──
    created_ids = [
        r[0] for r in db.query(AnnotationProject.id).filter(
            AnnotationProject.created_by == uid
        ).all()
    ]
    # ── 审核：按批次级门禁 —— 仅显示有 QC 已确认批次的项目 ──
    audit = []
    total_audit_startable = 0
    if created_ids:
        projs = {p.id: p for p in db.query(AnnotationProject).filter(
            AnnotationProject.id.in_(created_ids)
        ).all()}
        for pid, proj in projs.items():
            cfg = (proj.config or {})
            qc_confirmed = set(cfg.get("qc_confirmed_batches") or [])
            audit_passed = set(cfg.get("audit_passed_batches") or [])
            if not qc_confirmed:
                continue  # no QC-confirmed batches → not ready for audit
            batches_ready = len(qc_confirmed - audit_passed)  # confirmed but not yet audited
            batches_done = len(audit_passed)
            if batches_ready > 0 or batches_done > 0:
                total_audit_startable += batches_ready
                audit.append({
                    "project_id": pid, "project_name": proj.name,
                    "total_batches": max(1, math.ceil(
                        (db.query(sa_func.count(AnnotationTask.id)).filter(
                            AnnotationTask.project_id == pid
                        ).scalar() or 0) / _batch_size(proj)
                    )),
                    "batches_ready": batches_ready,
                    "batches_done": batches_done,
                    "startable": batches_ready,
                    "done": batches_done,
                })
        audit.sort(key=lambda x: -x["startable"])

    return {
        "counts": {
            "annotate": len(annotate), "annotate_todo": total_anno_todo,
            "qc": len(qc), "qc_startable": total_qc_startable,
            "audit": len(audit), "audit_startable": total_audit_startable,
        },
        "annotate": annotate,
        "qc": qc,
        "audit": audit,
    }
