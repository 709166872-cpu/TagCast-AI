"""Tests for the annotation workflow: project CRUD, task assignment,
annotation submission, review pass/reject, and rejected-task re-submission."""

import pytest
from app.models.dataset import Dataset, DatasetType, DatasetStatus, DatasetSample
from app.models.annotation import (
    AnnotationProject, AnnotationTemplate, ProjectMember, AnnotationTask,
    ProjectType, ProjectStatus, AnnotationTaskStatus,
)
from app.models.user import User, UserRole, UserStatus
from app.utils.security import get_password_hash


# ──────────────────────── Fixtures ────────────────────────

@pytest.fixture
def reviewer_user(db):
    user = User(
        username="reviewer_test",
        email="reviewer@test.com",
        password_hash=get_password_hash("Review123!@#"),
        role=UserRole.REVIEWER,
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def reviewer_headers(reviewer_user):
    from app.utils.security import create_access_token
    token = create_access_token(data={"sub": str(reviewer_user.id)})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sample_dataset(db, admin_user):
    ds = Dataset(
        name="Annotation Dataset",
        type=DatasetType.TEXT,
        status=DatasetStatus.READY,
        owner_id=admin_user.id,
        sample_count=3,
    )
    db.add(ds)
    db.flush()
    for i in range(1, 4):
        db.add(DatasetSample(
            dataset_id=ds.id,
            sample_index=i,
            raw_data={"text": f"Sample {i}"},
        ))
    db.commit()
    db.refresh(ds)
    return ds


@pytest.fixture
def template(db, admin_user):
    t = AnnotationTemplate(
        name="Text Classification",
        type="classification",
        config={"labels": ["pos", "neg"]},
        created_by=admin_user.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


@pytest.fixture
def project(db, admin_user, sample_dataset, template):
    p = AnnotationProject(
        name="Test Project",
        project_type=ProjectType.CLASSIFICATION,
        dataset_id=sample_dataset.id,
        template_id=template.id,
        status=ProjectStatus.DRAFT,
        total_count=sample_dataset.sample_count or 0,
        created_by=admin_user.id,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


# ──────────────────────── Project CRUD ────────────────────────

def test_create_project(client, admin_headers, sample_dataset):
    resp = client.post("/api/annotation/projects", headers=admin_headers, json={
        "name": "New Anno Project",
        "modality": "text",
        "annotation_method": "label",
        "dataset_id": sample_dataset.id,
        "config": {"rule": "single", "labels": [{"name": "pos"}, {"name": "neg"}]},
        "ai_assist": True,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "New Anno Project"
    assert data["status"] == "draft"
    assert data["modality"] == "text"
    assert data["annotation_method"] == "label"


def test_create_project_requires_modality(client, admin_headers, sample_dataset):
    # The rebuild requires modality + annotation_method (产品修改方案).
    resp = client.post("/api/annotation/projects", headers=admin_headers, json={
        "name": "Missing Taxonomy",
        "dataset_id": sample_dataset.id,
    })
    assert resp.status_code == 400


def test_list_projects(client, admin_headers, project):
    resp = client.get("/api/annotation/projects", headers=admin_headers)
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


def test_get_project(client, admin_headers, project):
    resp = client.get(f"/api/annotation/projects/{project.id}", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Test Project"


def test_update_project(client, admin_headers, project):
    resp = client.put(f"/api/annotation/projects/{project.id}", headers=admin_headers, json={
        "name": "Updated Project",
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated Project"


def test_delete_project(client, admin_headers, project):
    resp = client.delete(f"/api/annotation/projects/{project.id}", headers=admin_headers)
    assert resp.status_code == 200


# ──────────────────────── Members ────────────────────────

def test_add_member(client, admin_headers, project, normal_user):
    resp = client.post(f"/api/annotation/projects/{project.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id,
        "role": "annotator",
    })
    assert resp.status_code == 200
    assert resp.json()["user_id"] == normal_user.id


def test_add_duplicate_member(client, admin_headers, project, normal_user):
    client.post(f"/api/annotation/projects/{project.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id,
        "role": "annotator",
    })
    resp = client.post(f"/api/annotation/projects/{project.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id,
        "role": "annotator",
    })
    assert resp.status_code == 400


def test_list_members(client, admin_headers, project, normal_user):
    client.post(f"/api/annotation/projects/{project.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id,
        "role": "annotator",
    })
    resp = client.get(f"/api/annotation/projects/{project.id}/members", headers=admin_headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 1


# ──────────────────────── Templates ────────────────────────

def test_create_template(client, admin_headers):
    resp = client.post("/api/annotation/templates", headers=admin_headers, json={
        "name": "NER Template",
        "type": "ner",
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "NER Template"


def test_list_templates(client, admin_headers, template):
    resp = client.get("/api/annotation/templates", headers=admin_headers)
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


# ──────────────────────── Task Assignment ────────────────────────

def test_assign_tasks(client, admin_headers, project, normal_user, db):
    # Add annotator as member first
    client.post(f"/api/annotation/projects/{project.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id,
        "role": "annotator",
    })
    resp = client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["assigned"] == 3  # 3 samples in dataset


def test_assign_no_annotators(client, admin_headers, project):
    resp = client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers)
    assert resp.status_code == 400
    assert "No annotators" in resp.json()["detail"]


def test_assign_tasks_idempotent(client, admin_headers, project, normal_user):
    client.post(f"/api/annotation/projects/{project.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id, "role": "annotator",
    })
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers)
    resp = client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["assigned"] == 0


# ──────── Annotation Submit → Review Pass → Reject → Re-submit ────────

def _get_queue(client, headers, project_id=None):
    """Helper: GET workspace/queue and return the items list (handles new paginated format)."""
    qs = f"?project_id={project_id}" if project_id else ""
    resp = client.get(f"/api/annotation/workspace/queue{qs}", headers=headers)
    data = resp.json()
    return data["items"] if isinstance(data, dict) and "items" in data else data


def _setup_assigned_project(client, admin_headers, project, normal_user):
    """Helper: add member and assign tasks, return project_id."""
    client.post(f"/api/annotation/projects/{project.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id, "role": "annotator",
    })
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers)
    return project.id


def test_workspace_queue(client, user_headers, admin_headers, project, normal_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    resp = client.get("/api/annotation/workspace/queue", headers=user_headers)
    assert resp.status_code == 200
    data = resp.json()
    items = data["items"]
    assert data["total"] == 3
    assert len(items) == 3
    assert items[0]["status"] == "pending"


def test_submit_annotation(client, user_headers, admin_headers, project, normal_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]

    resp = client.post("/api/annotation/workspace/submit", headers=user_headers, json={
        "task_id": task_id,
        "annotation_result": {"label": "positive"},
    })
    assert resp.status_code == 200
    assert resp.json()["task_id"] == task_id


def test_submit_wrong_user(client, admin_headers, user_headers, project, normal_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]

    # Admin tries to submit annotator's task — should fail
    resp = client.post("/api/annotation/workspace/submit", headers=admin_headers, json={
        "task_id": task_id,
        "annotation_result": {"label": "positive"},
    })
    assert resp.status_code == 404


def test_save_draft(client, user_headers, admin_headers, project, normal_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]
    resp = client.post("/api/annotation/workspace/draft", headers=user_headers, json={
        "task_id": task_id, "draft": {"type": "label", "labels": ["pos"], "note": "wip"},
    })
    assert resp.status_code == 200
    # draft should come back on the queue so switching items keeps unsubmitted work
    q2 = _get_queue(client, user_headers)
    item = [q for q in q2 if q["task_id"] == task_id][0]
    assert item["draft"]["labels"] == ["pos"]


def test_ai_suggest_requires_ai_assist(client, user_headers, admin_headers, project, normal_user):
    # project fixture has ai_assist disabled → endpoint should refuse with 400
    _setup_assigned_project(client, admin_headers, project, normal_user)
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]
    resp = client.post("/api/annotation/workspace/ai-suggest", headers=user_headers, json={"task_id": task_id})
    assert resp.status_code == 400


def test_review_pass(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]

    # Submit annotation
    client.post("/api/annotation/workspace/submit", headers=user_headers, json={
        "task_id": task_id, "annotation_result": {"label": "positive"},
    })
    # Review pass
    resp = client.post(f"/api/annotation/review/{task_id}/pass", headers=reviewer_headers)
    assert resp.status_code == 200


def test_review_reject_then_resubmit(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]

    # Submit → Reject
    client.post("/api/annotation/workspace/submit", headers=user_headers, json={
        "task_id": task_id, "annotation_result": {"label": "wrong"},
    })
    resp = client.post(f"/api/annotation/review/{task_id}/reject", headers=reviewer_headers, json={
        "task_id": task_id, "result": "reject", "comment": "Please redo",
    })
    assert resp.status_code == 200

    # Rejected task appears in workspace queue with reject info
    queue2 = _get_queue(client, user_headers)
    rejected_items = [q for q in queue2 if q["task_id"] == task_id]
    assert len(rejected_items) == 1
    assert rejected_items[0]["status"] == "rejected"
    assert rejected_items[0]["reject_comment"] == "Please redo"

    # Re-submit the rejected task
    resp = client.post("/api/annotation/workspace/submit", headers=user_headers, json={
        "task_id": task_id, "annotation_result": {"label": "corrected"},
    })
    assert resp.status_code == 200


def test_review_requires_reviewer_role(client, user_headers, admin_headers, project, normal_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]
    client.post("/api/annotation/workspace/submit", headers=user_headers, json={
        "task_id": task_id, "annotation_result": {"label": "test"},
    })
    # Normal user (annotator), not assigned as reviewer and not the creator —
    # should be forbidden from quality-checking.
    resp = client.post(f"/api/annotation/review/{task_id}/pass", headers=user_headers)
    assert resp.status_code == 403


# ──────── 三级流程：标注 → 质检(QC) → 审核(Audit) ────────

def _submit_first_task(client, user_headers):
    queue = _get_queue(client, user_headers)
    task_id = queue[0]["task_id"]
    client.post("/api/annotation/workspace/submit", headers=user_headers, json={
        "task_id": task_id, "annotation_result": {"label": "x"},
    })
    return task_id


def test_qc_pass_moves_to_qc_passed(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    task_id = _submit_first_task(client, user_headers)
    resp = client.post(f"/api/annotation/review/{task_id}/pass", headers=reviewer_headers)
    assert resp.status_code == 200
    db.expire_all()
    t = db.query(AnnotationTask).filter(AnnotationTask.id == task_id).first()
    assert t.status == AnnotationTaskStatus.QC_PASSED  # 待审核，尚未 REVIEWED


def test_full_pipeline_audit_completes(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    task_id = _submit_first_task(client, user_headers)
    client.post(f"/api/annotation/review/{task_id}/pass", headers=reviewer_headers)
    # progress not incremented by QC alone
    p = client.get(f"/api/annotation/projects/{project.id}", headers=admin_headers).json()
    assert p["progress_count"] == 0
    # creator (admin) audits → done
    resp = client.post(f"/api/annotation/audit/{task_id}/pass", headers=admin_headers)
    assert resp.status_code == 200
    p2 = client.get(f"/api/annotation/projects/{project.id}", headers=admin_headers).json()
    assert p2["progress_count"] == 1
    db.expire_all()
    t = db.query(AnnotationTask).filter(AnnotationTask.id == task_id).first()
    assert t.status == AnnotationTaskStatus.REVIEWED


def test_audit_requires_creator(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    task_id = _submit_first_task(client, user_headers)
    client.post(f"/api/annotation/review/{task_id}/pass", headers=reviewer_headers)
    # reviewer is neither creator nor manager → cannot audit
    resp = client.post(f"/api/annotation/audit/{task_id}/pass", headers=reviewer_headers)
    assert resp.status_code == 403


def test_audit_requires_qc_passed_state(client, user_headers, admin_headers, project, normal_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    task_id = _submit_first_task(client, user_headers)
    # task is only SUBMITTED (QC not done) → audit must reject with 400
    resp = client.post(f"/api/annotation/audit/{task_id}/pass", headers=admin_headers)
    assert resp.status_code == 400


def test_qc_pass_requires_submitted_state(client, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    # Pre-assign reviewer to a not-yet-submitted task, then try to QC it → 400.
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 1, "role": "annotator"}],
    })
    client.post(f"/api/annotation/projects/{project.id}/assign-reviewers", headers=admin_headers, json={
        "assignments": [{"user_id": reviewer_user.id, "count": 1}],
    })
    # Grab the task ID directly from the DB (my-tasks now returns project-level data)
    task = db.query(AnnotationTask).filter(
        AnnotationTask.project_id == project.id,
        AnnotationTask.reviewer_id == reviewer_user.id,
    ).first()
    assert task is not None
    resp = client.post(f"/api/annotation/review/{task.id}/pass", headers=reviewer_headers)
    assert resp.status_code == 400  # 标注未提交，不能质检


# ──────── 分配：双角色 + 提交前预分配质检 ────────

def test_assign_reviewer_before_submit_waits(client, admin_headers, reviewer_headers, project, normal_user, reviewer_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)  # 3 PENDING annotation tasks
    resp = client.post(f"/api/annotation/projects/{project.id}/assign-reviewers", headers=admin_headers, json={
        "assignments": [{"user_id": reviewer_user.id, "count": 3}],
    })
    assert resp.status_code == 200
    assert resp.json()["assigned"] == 3  # 可在标注完成前预分配质检
    mt = client.get("/api/annotation/my-tasks", headers=reviewer_headers).json()
    assert mt["counts"]["qc"] == 1         # 1 project with QC tasks
    assert mt["counts"]["qc_startable"] == 0  # 上游未提交，无可质检
    proj = mt["qc"][0]
    assert proj["total"] == 3
    assert proj["startable"] == 0
    assert proj["waiting"] == 3             # all waiting for annotation


def test_assignment_summary_dual_role(client, admin_headers, project, normal_user):
    # 同一个人既是标注员又是质检员 —— 修复前会互相覆盖。
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 3, "role": "annotator"}],
    })
    client.post(f"/api/annotation/projects/{project.id}/assign-reviewers", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 1}],
    })
    s = client.get(f"/api/annotation/projects/{project.id}/assignment-summary", headers=admin_headers).json()
    anno_ids = [a["user_id"] for a in s["annotators"]]
    rev_ids = [r["user_id"] for r in s["reviewers"]]
    assert normal_user.id in anno_ids
    assert normal_user.id in rev_ids  # 同时出现在两个分区


def test_remove_reviewer_keeps_annotation(client, admin_headers, project, normal_user, db):
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 3, "role": "annotator"}],
    })
    client.post(f"/api/annotation/projects/{project.id}/assign-reviewers", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 2}],
    })
    resp = client.delete(f"/api/annotation/projects/{project.id}/reviewers/{normal_user.id}", headers=admin_headers)
    assert resp.status_code == 200
    db.expire_all()
    anno_count = db.query(AnnotationTask).filter(
        AnnotationTask.project_id == project.id, AnnotationTask.annotator_id == normal_user.id,
    ).count()
    rev_count = db.query(AnnotationTask).filter(
        AnnotationTask.project_id == project.id, AnnotationTask.reviewer_id == normal_user.id,
    ).count()
    assert anno_count == 3   # 标注任务保留
    assert rev_count == 0     # 仅清除质检分配


def test_my_tasks_buckets(client, user_headers, admin_headers, project, normal_user):
    _setup_assigned_project(client, admin_headers, project, normal_user)
    mt = client.get("/api/annotation/my-tasks", headers=user_headers).json()
    assert set(mt.keys()) >= {"counts", "annotate", "qc", "audit"}
    assert mt["counts"]["annotate"] == 1       # 1 project with pending tasks
    assert mt["counts"]["annotate_todo"] == 3  # 3 total items to annotate
    assert mt["annotate"][0]["project_id"] == project.id
    assert mt["annotate"][0]["todo"] == 3


# ──────── 审核三选一（通过 / 重新标注 / 重新质检）+ 通知 ────────

def _drive_to_qc_confirmed(client, admin_headers, user_headers, reviewer_headers,
                           project, normal_user, reviewer_user, db):
    """标注→提交→质检通过→质检确认批次1，返回 task_id 列表。批次1此时 QC 已确认、待审核。"""
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 3, "role": "annotator"}],
    })
    client.post(f"/api/annotation/projects/{project.id}/assign-reviewers", headers=admin_headers, json={
        "assignments": [{"user_id": reviewer_user.id, "count": 3, "sample_rate": 100}],
    })
    task_ids = [t.id for t in db.query(AnnotationTask).filter(
        AnnotationTask.project_id == project.id).order_by(AnnotationTask.id).all()]
    for tid in task_ids:
        client.post("/api/annotation/workspace/submit", headers=user_headers, json={
            "task_id": tid, "annotation_result": {"type": "label", "labels": ["x"]},
        })
    for tid in task_ids:
        client.post(f"/api/annotation/review/{tid}/pass", headers=reviewer_headers)
    r = client.post(f"/api/annotation/projects/{project.id}/qc-confirm", headers=admin_headers, json={
        "batch_number": 1, "action": "pass",
    })
    assert r.status_code == 200
    return task_ids


def test_audit_confirm_pass_completes_and_notifies(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    from app.models.system import Notification
    task_ids = _drive_to_qc_confirmed(client, admin_headers, user_headers, reviewer_headers, project, normal_user, reviewer_user, db)
    resp = client.post(f"/api/annotation/projects/{project.id}/audit-confirm", headers=admin_headers, json={
        "batch_number": 1, "action": "pass",
    })
    assert resp.status_code == 200
    db.expire_all()
    ts = db.query(AnnotationTask).filter(AnnotationTask.project_id == project.id).all()
    assert all(t.status == AnnotationTaskStatus.REVIEWED for t in ts)
    p = db.query(AnnotationProject).filter(AnnotationProject.id == project.id).first()
    assert p.progress_count == 3
    assert p.status == ProjectStatus.COMPLETED          # 全部审核通过 → 已完成
    # 标注员收到审核通过通知
    assert db.query(Notification).filter(Notification.user_id == normal_user.id).count() >= 1


def test_audit_confirm_reject_qc_requeues_to_qc(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    from app.models.system import Notification
    _drive_to_qc_confirmed(client, admin_headers, user_headers, reviewer_headers, project, normal_user, reviewer_user, db)
    resp = client.post(f"/api/annotation/projects/{project.id}/audit-confirm", headers=admin_headers, json={
        "batch_number": 1, "action": "reject_qc", "comment": "请复检",
    })
    assert resp.status_code == 200
    db.expire_all()
    ts = db.query(AnnotationTask).filter(AnnotationTask.project_id == project.id).all()
    # 退回质检：qc_passed → submitted，质检员保留
    assert all(t.status == AnnotationTaskStatus.SUBMITTED for t in ts)
    assert all(t.reviewer_id == reviewer_user.id for t in ts)
    p = db.query(AnnotationProject).filter(AnnotationProject.id == project.id).first()
    assert 1 not in (p.config.get("qc_confirmed_batches") or [])  # 批次需重新质检确认
    # 仅质检员收到通知（不通知标注员）
    assert db.query(Notification).filter(Notification.user_id == reviewer_user.id).count() >= 1
    assert db.query(Notification).filter(Notification.user_id == normal_user.id).count() == 0


def test_audit_confirm_reject_annotate_notifies_both(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    from app.models.system import Notification
    _drive_to_qc_confirmed(client, admin_headers, user_headers, reviewer_headers, project, normal_user, reviewer_user, db)
    resp = client.post(f"/api/annotation/projects/{project.id}/audit-confirm", headers=admin_headers, json={
        "batch_number": 1, "action": "reject_annotate", "comment": "请重标",
    })
    assert resp.status_code == 200
    db.expire_all()
    ts = db.query(AnnotationTask).filter(AnnotationTask.project_id == project.id).all()
    assert all(t.status == AnnotationTaskStatus.REJECTED for t in ts)  # 退回标注员
    # 标注员 + 质检员都收到通知
    assert db.query(Notification).filter(Notification.user_id == normal_user.id).count() >= 1
    assert db.query(Notification).filter(Notification.user_id == reviewer_user.id).count() >= 1


def test_audit_confirm_requires_qc_confirmed(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    # 标注→提交→质检通过，但未确认批次 → audit-confirm 应 400
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 3, "role": "annotator"}],
    })
    client.post(f"/api/annotation/projects/{project.id}/assign-reviewers", headers=admin_headers, json={
        "assignments": [{"user_id": reviewer_user.id, "count": 3, "sample_rate": 100}],
    })
    for t in db.query(AnnotationTask).filter(AnnotationTask.project_id == project.id).all():
        client.post("/api/annotation/workspace/submit", headers=user_headers, json={
            "task_id": t.id, "annotation_result": {"type": "label", "labels": ["x"]}})
    resp = client.post(f"/api/annotation/projects/{project.id}/audit-confirm", headers=admin_headers, json={
        "batch_number": 1, "action": "pass",
    })
    assert resp.status_code == 400  # 批次质检未确认


# ──────── 进度列阶段计算 + 成果详情 ────────

def _stage_of(client, headers, project_id):
    for p in client.get("/api/annotation/projects?limit=100", headers=headers).json():
        if p["id"] == project_id:
            return p
    return None


def test_pipeline_stage_annotation(client, admin_headers, project, normal_user):
    # 分配后未提交 → 标注阶段
    client.post(f"/api/annotation/projects/{project.id}/assign", headers=admin_headers, json={
        "assignments": [{"user_id": normal_user.id, "count": 3, "role": "annotator"}],
    })
    p = _stage_of(client, admin_headers, project.id)
    assert p["pipeline_stage"] == "annotation"
    assert p["stage_done"] == 0 and p["stage_total"] == 3


def test_pipeline_stage_audit_then_done(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    _drive_to_qc_confirmed(client, admin_headers, user_headers, reviewer_headers, project, normal_user, reviewer_user, db)
    # 质检全部通过且无待质检 → 审核阶段
    p = _stage_of(client, admin_headers, project.id)
    assert p["pipeline_stage"] == "audit"
    assert p["stage_done"] == 0 and p["stage_total"] == 3
    # 审核通过整批 → 完成阶段
    client.post(f"/api/annotation/projects/{project.id}/audit-confirm", headers=admin_headers, json={
        "batch_number": 1, "action": "pass"})
    p2 = _stage_of(client, admin_headers, project.id)
    assert p2["pipeline_stage"] == "done"
    assert p2["stage_done"] == 3 and p2["stage_total"] == 3


def test_project_results_endpoint(client, user_headers, admin_headers, reviewer_headers, project, normal_user, reviewer_user, db):
    _drive_to_qc_confirmed(client, admin_headers, user_headers, reviewer_headers, project, normal_user, reviewer_user, db)
    client.post(f"/api/annotation/projects/{project.id}/audit-confirm", headers=admin_headers, json={
        "batch_number": 1, "action": "pass"})
    r = client.get(f"/api/annotation/projects/{project.id}/results", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["project"]["id"] == project.id
    assert data["stage"]["stage"] == "done"
    assert data["stats"]["reviewed"] == 3
    assert data["total_items"] == 3
    assert len(data["items"]) == 3
    assert data["items"][0]["annotation_result"]["type"] == "label"
