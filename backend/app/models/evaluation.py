from sqlalchemy import Column, Integer, String, DateTime, Text, Float, ForeignKey, JSON
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base
import enum


class EvalStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class EvalType(str, enum.Enum):
    AUTO = "auto"
    MANUAL = "manual"
    BLIND = "blind"
    COMPARE = "compare"


class ModelStatus(str, enum.Enum):
    REGISTERED = "registered"
    DEPLOYED = "deployed"
    OFFLINE = "offline"


class EvaluationTask(Base):
    __tablename__ = "evaluation_tasks"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    model_name = Column(String(200), nullable=False)
    model_version = Column(String(50), nullable=True)
    model_type = Column(String(50), nullable=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=True)
    eval_type = Column(String(20), default="auto")
    status = Column(String(20), default="pending")
    overall_score = Column(Float, nullable=True)
    result = Column(JSON, default=dict)
    report_path = Column(String(500), nullable=True)
    metrics = Column(JSON, default=dict)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    dataset = relationship("Dataset", backref="evaluations")
    creator = relationship("User", backref="evaluations")


class EvalReport(Base):
    __tablename__ = "eval_reports"

    id = Column(Integer, primary_key=True, index=True)
    evaluation_id = Column(Integer, ForeignKey("evaluation_tasks.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=False)
    content = Column(JSON, default=dict)
    file_path = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    evaluation = relationship("EvaluationTask", backref="reports")


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(Integer, primary_key=True, index=True)
    model_name = Column(String(200), nullable=False, index=True)
    base_model = Column(String(200), nullable=True)
    version = Column(String(50), nullable=False)
    eval_score = Column(Float, nullable=True)
    status = Column(String(20), default="registered")
    file_path = Column(String(500), nullable=True)
    config = Column(JSON, default=dict)
    description = Column(Text, nullable=True)
    deployed_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    creator = relationship("User", backref="models")
