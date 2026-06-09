from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime
from app.database import get_db
from app.models.user import User
from app.models.label import LabelSet
from app.schemas.label import LabelSetCreate, LabelSetUpdate, LabelSetResponse
from app.dependencies import get_current_user

router = APIRouter(prefix="/api/labels", tags=["标签库"])


@router.get("", response_model=List[LabelSetResponse])
def list_label_sets(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    modality: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(LabelSet)
    # Non-admins only see their own label sets (mirrors template visibility).
    if current_user.role.value not in ("admin", "super_admin", "project_manager"):
        query = query.filter(LabelSet.created_by == current_user.id)
    if modality:
        # include modality-specific sets plus the generic (NULL) ones
        query = query.filter((LabelSet.modality == modality) | (LabelSet.modality.is_(None)))
    return query.offset(skip).limit(limit).all()


@router.post("", response_model=LabelSetResponse)
def create_label_set(
    data: LabelSetCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payload = data.dict()
    payload["labels"] = payload.get("labels") or []
    db_set = LabelSet(**payload, created_by=current_user.id)
    db.add(db_set)
    db.commit()
    db.refresh(db_set)
    return db_set


@router.get("/{label_set_id}", response_model=LabelSetResponse)
def get_label_set(
    label_set_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    label_set = db.query(LabelSet).filter(LabelSet.id == label_set_id).first()
    if not label_set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Label set not found")
    return label_set


@router.put("/{label_set_id}", response_model=LabelSetResponse)
def update_label_set(
    label_set_id: int,
    data: LabelSetUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    label_set = db.query(LabelSet).filter(LabelSet.id == label_set_id).first()
    if not label_set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Label set not found")
    if label_set.created_by != current_user.id and current_user.role.value not in ("admin", "super_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to update this label set")

    for field, value in data.dict(exclude_unset=True).items():
        setattr(label_set, field, value)
    label_set.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(label_set)
    return label_set


@router.delete("/{label_set_id}")
def delete_label_set(
    label_set_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    label_set = db.query(LabelSet).filter(LabelSet.id == label_set_id).first()
    if not label_set:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Label set not found")
    if label_set.created_by != current_user.id and current_user.role.value not in ("admin", "super_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete this label set")
    db.delete(label_set)
    db.commit()
    return {"message": "Label set deleted successfully"}
