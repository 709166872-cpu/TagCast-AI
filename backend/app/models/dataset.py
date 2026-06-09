from sqlalchemy import Column, Integer, String, DateTime, Enum, Text, Float, ForeignKey, JSON
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base
import enum


class DatasetType(str, enum.Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    THREE_D = "3d"


class DatasetStatus(str, enum.Enum):
    PENDING = "pending"
    CLEANING = "cleaning"
    READY = "ready"
    ANNOTATING = "annotating"
    COMPLETED = "completed"


class DatasetSourceType(str, enum.Enum):
    LOCAL = "local"
    URL = "url"
    S3 = "s3"
    API = "api"


class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    type = Column(Enum(DatasetType), nullable=False)
    status = Column(Enum(DatasetStatus), default=DatasetStatus.PENDING, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    quality_score = Column(Float, nullable=True)
    sample_count = Column(Integer, default=0)
    storage_size = Column(Integer, default=0)
    split_train = Column(Float, default=0.7)
    split_val = Column(Float, default=0.15)
    split_test = Column(Float, default=0.15)
    tags = Column(JSON, default=list)
    version = Column(String(20), default="1.0.0")
    source_type = Column(Enum(DatasetSourceType), default=DatasetSourceType.LOCAL)
    file_path = Column(String(500), nullable=True)
    meta_info = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    owner = relationship("User", backref="datasets")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    version = Column(String(20), nullable=False)
    description = Column(Text, nullable=True)
    sample_count = Column(Integer, default=0)
    file_path = Column(String(500), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    dataset = relationship("Dataset", backref="versions")


class DatasetSample(Base):
    __tablename__ = "dataset_samples"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    sample_index = Column(Integer, nullable=False)
    raw_data = Column(JSON, nullable=False)
    status = Column(String(20), default="active")
    annotation_status = Column(String(20), default="pending")
    quality_score = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    dataset = relationship("Dataset", backref="samples")


class DatasetFile(Base):
    __tablename__ = "dataset_files"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size = Column(Integer, default=0)
    file_type = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    dataset = relationship("Dataset", backref="files")
