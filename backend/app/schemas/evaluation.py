from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List, Dict, Any


class EvaluationTaskCreate(BaseModel):
    name: str
    model_name: str
    model_version: Optional[str] = None
    model_type: Optional[str] = None
    dataset_id: Optional[int] = None
    eval_type: str = "auto"
    metrics: Optional[Dict[str, Any]] = None


class EvaluationTaskUpdate(BaseModel):
    name: Optional[str] = None
    status: Optional[str] = None
    overall_score: Optional[float] = None
    result: Optional[Dict[str, Any]] = None
    metrics: Optional[Dict[str, Any]] = None


class EvaluationTaskResponse(BaseModel):
    id: int
    name: str
    model_name: str
    model_version: Optional[str] = None
    model_type: Optional[str] = None
    dataset_id: Optional[int] = None
    eval_type: str
    status: str
    overall_score: Optional[float] = None
    result: Optional[Dict[str, Any]] = None
    metrics: Optional[Dict[str, Any]] = None
    created_by: int
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class EvalReportResponse(BaseModel):
    id: int
    evaluation_id: int
    title: str
    content: Optional[Dict[str, Any]] = None
    file_path: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ModelVersionCreate(BaseModel):
    model_name: str
    base_model: Optional[str] = None
    version: str
    description: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    file_path: Optional[str] = None


class ModelVersionUpdate(BaseModel):
    description: Optional[str] = None
    status: Optional[str] = None
    eval_score: Optional[float] = None
    config: Optional[Dict[str, Any]] = None


class ModelVersionResponse(BaseModel):
    id: int
    model_name: str
    base_model: Optional[str] = None
    version: str
    eval_score: Optional[float] = None
    status: str
    file_path: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    description: Optional[str] = None
    deployed_at: Optional[datetime] = None
    created_by: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ModelCompareRequest(BaseModel):
    evaluation_ids: List[int]
