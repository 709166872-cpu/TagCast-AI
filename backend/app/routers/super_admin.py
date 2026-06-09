"""Super Admin API — platform-wide management endpoints.

All endpoints require the `super_admin` role. Sensitive mutations
require `confirm_password` in the request body for re-authentication.
Every write operation is logged to the `super_admin_logs` table.
"""

import logging
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import func as sa_func, text as sa_text
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_super_admin
from app.models.user import User, UserRole, UserStatus
from app.models.dataset import Dataset, DatasetSample
from app.models.annotation import AnnotationProject, AnnotationTask, AnnotationTaskStatus
from app.models.evaluation import EvaluationTask
from app.models.team import Team, TeamMember
from app.models.system import OperationLog, SystemSetting
from app.models.super_admin import SuperAdminLog, SystemConfigHistory
from app.utils.security import verify_password, get_password_hash

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/super-admin", tags=["超级管理员"])


# ──────────────────────── Helpers ────────────────────────

def _log_action(
    db: Session, admin: User, action: str, request: Request,
    target_type: str = None, target_id: int = None,
    old_value=None, new_value=None, reason: str = None,
):
    """Write an immutable audit record for this Super Admin action."""
    entry = SuperAdminLog(
        admin_id=admin.id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent", "")[:255],
    )
    db.add(entry)


def _verify_confirm_password(user: User, password: str):
    """Re-authenticate the Super Admin before a sensitive operation."""
    if not password or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password confirmation failed",
        )


# ──────────────────────── Schemas ────────────────────────

class ConfirmAction(BaseModel):
    confirm_password: str
    reason: Optional[str] = None


class UserRoleChange(ConfirmAction):
    role: str


class UserStatusChange(ConfirmAction):
    user_status: str  # renamed to avoid Pydantic conflict


class ResetPasswordAction(ConfirmAction):
    new_password: str


class SystemConfigUpdate(ConfirmAction):
    settings: dict


# ──────────── Page 1: Platform Dashboard ────────────

@router.get("/dashboard")
def platform_dashboard(
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Platform overview stats for the Super Admin dashboard."""
    total_users = db.query(sa_func.count(User.id)).scalar()
    active_users = db.query(sa_func.count(User.id)).filter(User.status == UserStatus.ACTIVE).scalar()

    # Users active in last 24h
    yesterday = datetime.utcnow() - timedelta(hours=24)
    active_24h = db.query(sa_func.count(User.id)).filter(User.last_login_at >= yesterday).scalar()

    total_datasets = db.query(sa_func.count(Dataset.id)).scalar()
    total_samples = db.query(sa_func.count(DatasetSample.id)).scalar()
    total_projects = db.query(sa_func.count(AnnotationProject.id)).scalar()
    active_projects = db.query(sa_func.count(AnnotationProject.id)).filter(
        AnnotationProject.status == "active"
    ).scalar()

    total_tasks = db.query(sa_func.count(AnnotationTask.id)).scalar()
    completed_tasks = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.status == AnnotationTaskStatus.REVIEWED
    ).scalar()

    # Today's annotations
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today_annotations = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.submitted_at >= today_start
    ).scalar()

    total_evaluations = db.query(sa_func.count(EvaluationTask.id)).scalar()
    total_teams = db.query(sa_func.count(Team.id)).scalar()

    # Storage usage
    total_storage = db.query(sa_func.coalesce(sa_func.sum(Dataset.storage_size), 0)).scalar()

    # Role distribution
    role_dist = db.query(
        User.role, sa_func.count(User.id)
    ).group_by(User.role).all()

    # Recent anomalies: failed operations in last 24h
    recent_errors = db.query(sa_func.count(OperationLog.id)).filter(
        OperationLog.created_at >= yesterday,
        OperationLog.action.like("%denied%"),
    ).scalar()

    return {
        "users": {
            "total": total_users,
            "active": active_users,
            "active_24h": active_24h,
            "role_distribution": {r.value: c for r, c in role_dist},
        },
        "data": {
            "datasets": total_datasets,
            "samples": total_samples,
            "storage_bytes": total_storage,
        },
        "annotation": {
            "projects": total_projects,
            "active_projects": active_projects,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "today_annotations": today_annotations,
        },
        "evaluation": {
            "total": total_evaluations,
        },
        "teams": total_teams,
        "security": {
            "denied_operations_24h": recent_errors,
        },
    }


# ──────────── Page 2: User Management ────────────

@router.get("/users")
def list_all_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    role: Optional[str] = None,
    user_status: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = None,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    if user_status:
        query = query.filter(User.status == user_status)
    if search:
        query = query.filter(
            (User.username.ilike(f"%{search}%")) | (User.email.ilike(f"%{search}%"))
        )
    total = query.count()
    users = query.order_by(User.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "total": total,
        "items": [
            {
                "id": u.id,
                "username": u.username,
                "email": u.email,
                "role": u.role.value,
                "status": u.status.value,
                "last_login_at": u.last_login_at,
                "created_at": u.created_at,
            }
            for u in users
        ],
    }


@router.get("/users/{user_id}")
def get_user_detail(
    user_id: int,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Gather user stats
    dataset_count = db.query(sa_func.count(Dataset.id)).filter(Dataset.owner_id == user_id).scalar()
    task_count = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.annotator_id == user_id
    ).scalar()
    completed_tasks = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.annotator_id == user_id,
        AnnotationTask.status == AnnotationTaskStatus.REVIEWED,
    ).scalar()

    # Recent operations
    recent_ops = db.query(OperationLog).filter(
        OperationLog.user_id == user_id
    ).order_by(OperationLog.created_at.desc()).limit(20).all()

    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role.value,
        "status": user.status.value,
        "avatar": user.avatar,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
        "stats": {
            "datasets": dataset_count,
            "total_tasks": task_count,
            "completed_tasks": completed_tasks,
        },
        "recent_operations": [
            {
                "action": op.action,
                "resource_type": op.resource_type,
                "ip_address": op.ip_address,
                "created_at": op.created_at,
            }
            for op in recent_ops
        ],
    }


@router.post("/users/{user_id}/change-role")
def change_user_role(
    user_id: int,
    data: UserRoleChange,
    request: Request,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    _verify_confirm_password(current_user, data.confirm_password)

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user.role == UserRole.SUPER_ADMIN:
        raise HTTPException(status_code=403, detail="Cannot change Super Admin role")

    if data.role == "super_admin":
        raise HTTPException(status_code=403, detail="Cannot assign Super Admin role")

    old_role = user.role.value
    try:
        new_role = UserRole(data.role)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid role: {data.role}")

    user.role = new_role
    _log_action(
        db, current_user, "change_role", request,
        target_type="user", target_id=user_id,
        old_value={"role": old_role}, new_value={"role": data.role},
        reason=data.reason,
    )
    db.commit()
    return {"message": f"User role changed from {old_role} to {data.role}"}


@router.post("/users/{user_id}/change-status")
def change_user_status(
    user_id: int,
    data: UserStatusChange,
    request: Request,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    _verify_confirm_password(current_user, data.confirm_password)

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user.role == UserRole.SUPER_ADMIN:
        raise HTTPException(status_code=403, detail="Cannot disable Super Admin")

    old_status = user.status.value
    try:
        new_status = UserStatus(data.user_status)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid status: {data.user_status}")

    user.status = new_status
    _log_action(
        db, current_user, "change_status", request,
        target_type="user", target_id=user_id,
        old_value={"status": old_status}, new_value={"status": data.user_status},
        reason=data.reason,
    )
    db.commit()
    return {"message": f"User status changed from {old_status} to {data.user_status}"}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(
    user_id: int,
    data: ResetPasswordAction,
    request: Request,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    _verify_confirm_password(current_user, data.confirm_password)

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user.role == UserRole.SUPER_ADMIN:
        raise HTTPException(status_code=403, detail="Cannot reset Super Admin password via this endpoint")

    user.password_hash = get_password_hash(data.new_password)
    _log_action(
        db, current_user, "reset_password", request,
        target_type="user", target_id=user_id,
        reason=data.reason,
    )
    db.commit()
    return {"message": "Password reset successfully"}


# ──────────── Page 3: Project Management ────────────

@router.get("/projects")
def list_all_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    project_status: Optional[str] = Query(None, alias="status"),
    project_type: Optional[str] = None,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    query = db.query(AnnotationProject)
    if project_status:
        query = query.filter(AnnotationProject.status == project_status)
    if project_type:
        query = query.filter(AnnotationProject.project_type == project_type)

    total = query.count()
    projects = query.order_by(AnnotationProject.created_at.desc()).offset(skip).limit(limit).all()

    result = []
    for p in projects:
        creator = db.query(User.username).filter(User.id == p.created_by).scalar()
        result.append({
            "id": p.id,
            "name": p.name,
            "project_type": p.project_type.value,
            "status": p.status.value,
            "progress_count": p.progress_count or 0,
            "total_count": p.total_count or 0,
            "creator": creator,
            "created_at": p.created_at,
        })

    return {"total": total, "items": result}


@router.post("/projects/{project_id}/force-archive")
def force_archive_project(
    project_id: int,
    data: ConfirmAction,
    request: Request,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    _verify_confirm_password(current_user, data.confirm_password)

    project = db.query(AnnotationProject).filter(AnnotationProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    old_status = project.status.value
    project.status = "archived"
    _log_action(
        db, current_user, "force_archive", request,
        target_type="project", target_id=project_id,
        old_value={"status": old_status}, new_value={"status": "archived"},
        reason=data.reason,
    )
    db.commit()
    return {"message": "Project archived"}


# ──────────── Page 4: System Configuration ────────────

@router.get("/settings")
def get_system_settings(
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    settings_list = db.query(SystemSetting).all()
    return {s.key: s.value for s in settings_list}


@router.put("/settings")
def update_system_settings(
    data: SystemConfigUpdate,
    request: Request,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    _verify_confirm_password(current_user, data.confirm_password)

    for key, new_value in data.settings.items():
        existing = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        old_value = existing.value if existing else None

        if existing:
            existing.value = new_value
        else:
            db.add(SystemSetting(key=key, value=new_value))

        # Record history
        db.add(SystemConfigHistory(
            key=key,
            old_value=old_value,
            new_value=new_value,
            changed_by=current_user.id,
            change_reason=data.reason,
        ))

    _log_action(
        db, current_user, "update_settings", request,
        target_type="system_settings",
        new_value=data.settings,
        reason=data.reason,
    )
    db.commit()
    return {"message": f"Updated {len(data.settings)} setting(s)"}


@router.get("/settings/history")
def get_settings_history(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    total = db.query(sa_func.count(SystemConfigHistory.id)).scalar()
    records = db.query(SystemConfigHistory).order_by(
        SystemConfigHistory.created_at.desc()
    ).offset(skip).limit(limit).all()

    return {
        "total": total,
        "items": [
            {
                "id": r.id,
                "key": r.key,
                "old_value": r.old_value,
                "new_value": r.new_value,
                "changed_by": r.changed_by,
                "change_reason": r.change_reason,
                "created_at": r.created_at,
            }
            for r in records
        ],
    }


# ──────────── Page 5: Analytics ────────────

@router.get("/analytics")
def platform_analytics(
    days: int = Query(7, ge=1, le=90),
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    since = datetime.utcnow() - timedelta(days=days)

    # New users per day
    new_users = db.query(sa_func.count(User.id)).filter(User.created_at >= since).scalar()

    # Annotations per day (submitted tasks)
    annotations_period = db.query(sa_func.count(AnnotationTask.id)).filter(
        AnnotationTask.submitted_at >= since
    ).scalar()

    # Top annotators by completed tasks
    top_annotators = db.query(
        User.username,
        sa_func.count(AnnotationTask.id).label("count"),
    ).join(AnnotationTask, AnnotationTask.annotator_id == User.id).filter(
        AnnotationTask.status == AnnotationTaskStatus.REVIEWED,
        AnnotationTask.reviewed_at >= since,
    ).group_by(User.username).order_by(sa_func.count(AnnotationTask.id).desc()).limit(10).all()

    # Top teams by storage
    top_teams_storage = db.query(
        Team.name,
        sa_func.coalesce(sa_func.sum(Dataset.storage_size), 0).label("storage"),
    ).outerjoin(
        User, User.id == Team.created_by
    ).outerjoin(
        Dataset, Dataset.owner_id == User.id
    ).group_by(Team.name).order_by(sa_func.sum(Dataset.storage_size).desc()).limit(10).all()

    return {
        "period_days": days,
        "new_users": new_users,
        "annotations_in_period": annotations_period,
        "top_annotators": [{"username": u, "completed": c} for u, c in top_annotators],
        "top_teams_by_storage": [{"team": t, "storage_bytes": int(s)} for t, s in top_teams_storage],
    }


# ──────────── Page 6: Audit Logs ────────────

@router.get("/audit-logs")
def list_all_audit_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user_id: Optional[int] = None,
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    query = db.query(OperationLog)
    if user_id:
        query = query.filter(OperationLog.user_id == user_id)
    if action:
        query = query.filter(OperationLog.action.ilike(f"%{action}%"))
    if resource_type:
        query = query.filter(OperationLog.resource_type == resource_type)

    total = query.count()
    logs = query.order_by(OperationLog.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "total": total,
        "items": [
            {
                "id": log.id,
                "user_id": log.user_id,
                "action": log.action,
                "resource_type": log.resource_type,
                "resource_id": log.resource_id,
                "detail": log.detail,
                "ip_address": log.ip_address,
                "created_at": log.created_at,
            }
            for log in logs
        ],
    }


@router.get("/super-logs")
def list_super_admin_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Super Admin's own operation audit trail."""
    total = db.query(sa_func.count(SuperAdminLog.id)).scalar()
    logs = db.query(SuperAdminLog).order_by(
        SuperAdminLog.created_at.desc()
    ).offset(skip).limit(limit).all()

    return {
        "total": total,
        "items": [
            {
                "id": log.id,
                "admin_id": log.admin_id,
                "action": log.action,
                "target_type": log.target_type,
                "target_id": log.target_id,
                "old_value": log.old_value,
                "new_value": log.new_value,
                "reason": log.reason,
                "ip_address": log.ip_address,
                "created_at": log.created_at,
            }
            for log in logs
        ],
    }


# ──────────── Page 7: Maintenance ────────────

@router.get("/maintenance/health")
def system_health_detail(
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Detailed system health for Super Admin."""
    # DB check
    db_ok = False
    try:
        db.execute(sa_text("SELECT 1"))
        db_ok = True
    except Exception:
        pass

    # Redis check
    redis_ok = False
    redis_info = {}
    try:
        from app.utils.token_blacklist import _get_redis
        r = _get_redis()
        r.ping()
        redis_ok = True
        info = r.info(section="memory")
        redis_info = {
            "used_memory_human": info.get("used_memory_human", "unknown"),
            "connected_clients": r.info(section="clients").get("connected_clients", 0),
        }
    except Exception:
        pass

    # DB pool stats
    pool = db.bind.pool
    pool_info = {
        "pool_size": pool.size(),
        "checked_out": pool.checkedout(),
        "overflow": pool.overflow(),
    }

    # Table row counts
    table_counts = {
        "users": db.query(sa_func.count(User.id)).scalar(),
        "datasets": db.query(sa_func.count(Dataset.id)).scalar(),
        "samples": db.query(sa_func.count(DatasetSample.id)).scalar(),
        "annotation_tasks": db.query(sa_func.count(AnnotationTask.id)).scalar(),
        "evaluations": db.query(sa_func.count(EvaluationTask.id)).scalar(),
        "operation_logs": db.query(sa_func.count(OperationLog.id)).scalar(),
    }

    return {
        "database": {"ok": db_ok, "pool": pool_info},
        "redis": {"ok": redis_ok, **redis_info},
        "table_counts": table_counts,
    }
