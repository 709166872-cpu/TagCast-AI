from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.models.dataset import DatasetType, DatasetStatus, DatasetSourceType


class DatasetBase(BaseModel):
    name: str
    description: Optional[str] = None
    type: DatasetType
    tags: Optional[List[str]] = None
    split_train: Optional[float] = 0.7
    split_val: Optional[float] = 0.15
    split_test: Optional[float] = 0.15
    meta_info: Optional[Dict[str, Any]] = Field(default=None, alias="metadata")

    class Config:
        populate_by_name = True


class DatasetCreate(DatasetBase):
    pass


class DatasetUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[DatasetStatus] = None
    tags: Optional[List[str]] = None
    split_train: Optional[float] = None
    split_val: Optional[float] = None
    split_test: Optional[float] = None
    meta_info: Optional[Dict[str, Any]] = Field(default=None, alias="metadata")

    class Config:
        populate_by_name = True


class DatasetResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    type: DatasetType
    status: DatasetStatus
    owner_id: int
    quality_score: Optional[float] = None
    sample_count: int
    storage_size: int
    split_train: Optional[float] = None
    split_val: Optional[float] = None
    split_test: Optional[float] = None
    tags: Optional[List[str]] = None
    version: str
    source_type: DatasetSourceType
    file_path: Optional[str] = None
    meta_info: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class DatasetListResponse(BaseModel):
    total: int
    items: List[DatasetResponse]


class DatasetVersionBase(BaseModel):
    version: str
    description: Optional[str] = None


class DatasetVersionCreate(DatasetVersionBase):
    pass


class DatasetVersionResponse(DatasetVersionBase):
    id: int
    dataset_id: int
    sample_count: int
    file_path: Optional[str] = None
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


class DatasetSampleBase(BaseModel):
    sample_index: int
    raw_data: Dict[str, Any]


class DatasetSampleResponse(DatasetSampleBase):
    id: int
    dataset_id: int
    status: str
    annotation_status: str
    quality_score: Optional[float] = None
    created_at: datetime

    class Config:
        from_attributes = True


class DatasetFileResponse(BaseModel):
    id: int
    dataset_id: int
    filename: str
    file_path: str
    file_size: int
    file_type: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True
