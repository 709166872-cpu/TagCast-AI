import logging
import secrets
import hashlib
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, text as sa_text
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from pydantic import BaseModel
from app.database import get_db
from app.models.user import User
from app.models.dataset import Dataset
from app.models.annotation import AnnotationProject, AnnotationTask
from app.models.system import OperationLog, SystemSetting, Notification, ApiKey
from app.dependencies import get_current_user, require_admin

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/system", tags=["系统管理"])

from app.config import get_settings as _get_settings
_settings = _get_settings()


@router.get("/allowed-extensions")
def get_allowed_extensions(
    dataset_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Return allowed file extensions, optionally filtered by dataset type."""
    type_map = _settings.TYPE_EXTENSION_MAP
    if dataset_type and dataset_type in type_map:
        return {"extensions": type_map[dataset_type]}
    return {"extensions": _settings.ALLOWED_UPLOAD_EXTENSIONS, "by_type": type_map}


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    checks = {"database": "ok", "timestamp": datetime.utcnow().isoformat(), "version": "1.0.0"}
    overall = "healthy"

    try:
        db.execute(sa_text("SELECT 1"))
    except Exception as e:
        checks["database"] = f"error: {e}"
        overall = "unhealthy"

    try:
        import redis
        from app.config import get_settings as _gs
        r = redis.from_url(_gs().REDIS_URL, socket_connect_timeout=2)
        r.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"
        overall = "degraded"

    checks["status"] = overall
    return checks


@router.get("/dashboard/stats")
def get_dashboard_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    total_users = db.query(User).count()
    total_datasets = db.query(Dataset).count()
    total_projects = db.query(AnnotationProject).count()
    total_tasks = db.query(AnnotationTask).count()
    
    completed_tasks = db.query(AnnotationTask).filter(
        AnnotationTask.status == "reviewed"
    ).count()
    
    recent_datasets = db.query(Dataset).order_by(Dataset.created_at.desc()).limit(5).all()
    recent_projects = db.query(AnnotationProject).order_by(AnnotationProject.created_at.desc()).limit(5).all()
    
    return {
        "overview": {
            "total_users": total_users,
            "total_datasets": total_datasets,
            "total_projects": total_projects,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "completion_rate": (completed_tasks / total_tasks * 100) if total_tasks > 0 else 0
        },
        "recent_datasets": [
            {
                "id": d.id,
                "name": d.name,
                "type": d.type.value,
                "created_at": d.created_at
            } for d in recent_datasets
        ],
        "recent_projects": [
            {
                "id": p.id,
                "name": p.name,
                "type": p.project_type.value,
                "progress": f"{p.progress_count}/{p.total_count}" if p.total_count > 0 else "0/0",
                "created_at": p.created_at
            } for p in recent_projects
        ]
    }


@router.get("/logs")
def get_operation_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    user_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(OperationLog).options(joinedload(OperationLog.user))

    if action:
        query = query.filter(OperationLog.action == action)
    if resource_type:
        query = query.filter(OperationLog.resource_type == resource_type)
    if user_id:
        query = query.filter(OperationLog.user_id == user_id)

    total = query.count()
    logs = query.order_by(OperationLog.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "total": total,
        "logs": [
            {
                "id": log.id,
                "user_id": log.user_id,
                "username": log.user.username if log.user else None,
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


_DEFAULT_SETTINGS = {
    "platform_name": "TagCast",
    "version": "1.0.0",
    "features": {
        "ai_assistance": True,
        "multi_modal": True,
        "review_workflow": True,
    },
}


@router.get("/settings")
def get_system_settings(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    rows = db.query(SystemSetting).all()
    result = dict(_DEFAULT_SETTINGS)
    for row in rows:
        result[row.key] = row.value
    return result


@router.put("/settings")
def update_system_settings(
    payload: Dict[str, Any],
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    for key, value in payload.items():
        setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if setting:
            setting.value = value
            setting.updated_by = current_user.id
        else:
            setting = SystemSetting(
                key=key, value=value,
                updated_by=current_user.id
            )
            db.add(setting)
    db.commit()
    return {"message": "Settings updated successfully"}


# ---- 通知系统 ----

@router.get("/notifications")
def list_notifications(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    unread_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Notification).filter(Notification.user_id == current_user.id)
    if unread_only:
        query = query.filter(Notification.is_read == False)

    total = query.count()
    notifications = query.order_by(Notification.created_at.desc()).offset(skip).limit(limit).all()
    unread_count = db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.is_read == False
    ).count()

    return {
        "total": total,
        "unread_count": unread_count,
        "items": [
            {
                "id": n.id,
                "title": n.title,
                "content": n.content,
                "type": n.type,
                "is_read": n.is_read,
                "link": n.link,
                "created_at": n.created_at,
            }
            for n in notifications
        ]
    }


@router.post("/notifications/send")
def send_notification(
    body: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Send a notification to a user identified by username or email."""
    username = body.get("username", "").strip()
    email = body.get("email", "").strip()
    title = body.get("title", "")
    content = body.get("content", "")
    notif_type = body.get("type", "info")
    link = body.get("link")

    if not username and not email:
        raise HTTPException(status_code=400, detail="请提供用户名或邮箱")
    if not title:
        raise HTTPException(status_code=400, detail="标题不能为空")

    # Find the target user
    query = db.query(User)
    if username:
        query = query.filter(User.username == username)
    elif email:
        query = query.filter(User.email == email)
    target = query.first()
    if not target:
        raise HTTPException(status_code=404, detail="未找到该用户")

    notif = Notification(
        user_id=target.id,
        title=title,
        content=content,
        type=notif_type,
        link=link,
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)
    return {"message": "通知已发送", "notification_id": notif.id, "target_user": target.username}


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    notification = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.user_id == current_user.id
    ).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")

    notification.is_read = True
    db.commit()
    return {"message": "Marked as read"}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.is_read == False
    ).update({"is_read": True})
    db.commit()
    return {"message": "All notifications marked as read"}


# ---- API Key 管理 ----

class ApiKeyCreate(BaseModel):
    name: str
    scopes: List[str] = []
    expires_days: Optional[int] = 90


@router.get("/api-keys")
def list_api_keys(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    keys = db.query(ApiKey).filter(ApiKey.owner_id == current_user.id).all()
    return [
        {
            "id": k.id,
            "name": k.name,
            "prefix": k.prefix,
            "scopes": k.scopes,
            "last_used_at": k.last_used_at,
            "expires_at": k.expires_at,
            "created_at": k.created_at,
        }
        for k in keys
    ]


@router.post("/api-keys")
def create_api_key(
    data: ApiKeyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    raw_key = "df_" + secrets.token_hex(32)
    prefix = raw_key[:10]
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()

    expires_at = None
    if data.expires_days:
        expires_at = datetime.utcnow() + timedelta(days=data.expires_days)

    api_key = ApiKey(
        name=data.name,
        key_hash=key_hash,
        prefix=prefix,
        scopes=data.scopes,
        owner_id=current_user.id,
        expires_at=expires_at,
    )
    db.add(api_key)
    db.commit()
    db.refresh(api_key)

    return {
        "id": api_key.id,
        "name": api_key.name,
        "key": raw_key,
        "prefix": prefix,
        "scopes": api_key.scopes,
        "expires_at": api_key.expires_at,
        "message": "Please save this key securely. It will not be shown again."
    }


@router.delete("/api-keys/{key_id}")
def delete_api_key(
    key_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    api_key = db.query(ApiKey).filter(
        ApiKey.id == key_id,
        ApiKey.owner_id == current_user.id
    ).first()
    if not api_key:
        raise HTTPException(status_code=404, detail="API key not found")

    db.delete(api_key)
    db.commit()
    return {"message": "API key deleted"}
