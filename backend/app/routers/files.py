"""Authenticated file download endpoint.

Replaces the old StaticFiles mount at /uploads which served files
without any access control.
"""

import os
import logging
import mimetypes

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.user import User
from app.models.dataset import Dataset, DatasetFile
from app.dependencies import get_current_user
from app.utils.security import decode_token
from app.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/files", tags=["文件下载"])
settings = get_settings()
_security = HTTPBearer(auto_error=False)


def _get_user_from_token_or_query(
    credentials: Optional[HTTPAuthorizationCredentials],
    token_param: Optional[str],
    db: Session,
) -> User:
    """Authenticate via Authorization header or ?token= query param.
    The query param is needed for <img>/<video>/<audio> tags that can't send headers."""
    raw_token = None
    if credentials:
        raw_token = credentials.credentials
    elif token_param:
        raw_token = token_param

    if not raw_token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    payload = decode_token(raw_token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="Invalid token")

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token")

    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


@router.get("/{file_id}")
def download_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Download an uploaded file with ownership / admin check."""
    db_file = db.query(DatasetFile).filter(DatasetFile.id == file_id).first()
    if not db_file:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )

    # Verify user has access to the dataset that owns this file
    dataset = db.query(Dataset).filter(Dataset.id == db_file.dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found",
        )

    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this file",
        )

    # Resolve and validate the path to prevent traversal
    file_path = os.path.abspath(db_file.file_path)
    upload_root = os.path.abspath(settings.UPLOAD_DIR)
    if not file_path.startswith(upload_root):
        logger.warning(f"Path traversal attempt: {db_file.file_path}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid file path",
        )

    if not os.path.isfile(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found on disk",
        )

    media_type = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    return FileResponse(
        path=file_path,
        filename=db_file.filename,
        media_type=media_type,
    )


@router.get("/uploads/{dataset_id}/{filename}")
def download_file_by_path(
    dataset_id: int,
    filename: str,
    token: Optional[str] = Query(None, description="Auth token for media tags"),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_security),
    db: Session = Depends(get_db),
):
    """Serve uploaded media files by dataset_id/filename.

    Supports auth via Authorization header OR ?token= query param
    (needed for <img>, <video>, <audio> tags that can't send headers).
    """
    current_user = _get_user_from_token_or_query(credentials, token, db)

    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found",
        )

    if dataset.owner_id != current_user.id and current_user.role.value not in ("admin", "super_admin"):
        from app.models.annotation import AnnotationProject, ProjectMember
        is_member = db.query(ProjectMember).join(
            AnnotationProject,
            AnnotationProject.id == ProjectMember.project_id,
        ).filter(
            AnnotationProject.dataset_id == dataset_id,
            ProjectMember.user_id == current_user.id,
        ).first()
        if not is_member:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access this file",
            )

    # Sanitize filename to prevent path traversal
    safe_filename = os.path.basename(filename)
    file_path = os.path.abspath(
        os.path.join(settings.UPLOAD_DIR, str(dataset_id), safe_filename)
    )
    upload_root = os.path.abspath(settings.UPLOAD_DIR)
    if not file_path.startswith(upload_root):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid file path",
        )

    if not os.path.isfile(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found on disk",
        )

    media_type = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    return FileResponse(path=file_path, media_type=media_type)
