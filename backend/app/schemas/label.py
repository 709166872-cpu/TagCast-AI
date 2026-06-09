from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List, Dict, Any


class LabelSetBase(BaseModel):
    name: str
    description: Optional[str] = None
    modality: Optional[str] = None
    labels: Optional[List[Dict[str, Any]]] = None  # [{name, color, key?, value?}]


class LabelSetCreate(LabelSetBase):
    pass


class LabelSetUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    modality: Optional[str] = None
    labels: Optional[List[Dict[str, Any]]] = None


class LabelSetResponse(LabelSetBase):
    id: int
    created_by: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True
