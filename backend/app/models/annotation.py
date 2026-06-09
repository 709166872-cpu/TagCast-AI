from sqlalchemy import Column, Integer, String, DateTime, Enum, Text, Float, Boolean, ForeignKey, JSON
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base
import enum


class ProjectType(str, enum.Enum):
    QA = "qa"
    NER = "ner"
    CLASSIFICATION = "classification"
    DETECTION = "detection"
    SEGMENTATION = "segmentation"
    TRANSCRIPTION = "transcription"
    VQA = "vqa"
    TRACKING = "tracking"


# ── New modality + annotation-method taxonomy (产品修改方案 重做) ──
# Stored as plain strings on the project for flexibility. The five modalities
# and their permitted annotation methods are the single source of truth shared
# with the frontend registry (assets/js/annotation-config.js).
MODALITIES = ("text", "image", "audio", "video", "point_cloud")
ANNOTATION_METHODS = (
    "label", "score", "handwrite", "rank",   # text-centric (label/score/handwrite reused cross-modality)
    "bbox2d",                                 # image boxes / polygon / keypoint / mask
    "frame",                                  # video frame annotation
    "cuboid3d", "tracking3d",                 # point cloud
)

# Legacy project_type → (modality, annotation_method) mapping so old projects
# created before the rebuild still open in the new config-driven workspace.
_LEGACY_TYPE_MAP = {
    "qa": ("text", "handwrite"),
    "ner": ("text", "label"),
    "classification": ("text", "label"),
    "detection": ("image", "bbox2d"),
    "segmentation": ("image", "bbox2d"),
    "transcription": ("audio", "handwrite"),
    "vqa": ("image", "handwrite"),
    "tracking": ("video", "frame"),
}


def derive_modality_method(project) -> tuple:
    """Return (modality, annotation_method) for a project, falling back to a
    mapping from the legacy project_type when the new columns are empty."""
    modality = getattr(project, "modality", None)
    method = getattr(project, "annotation_method", None)
    if modality and method:
        return modality, method
    pt = getattr(project, "project_type", None)
    pt_val = pt.value if hasattr(pt, "value") else pt
    mapped = _LEGACY_TYPE_MAP.get(pt_val, ("text", "handwrite"))
    return modality or mapped[0], method or mapped[1]


class ProjectStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class ReviewMode(str, enum.Enum):
    NONE = "none"
    PRIMARY = "primary"
    FINAL = "final"
    THREE_LEVEL = "three_level"


class AnnotationProject(Base):
    __tablename__ = "annotation_projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    # Legacy type — nullable now; new projects use modality + annotation_method.
    project_type = Column(Enum(ProjectType), nullable=True)
    # New taxonomy (产品修改方案 重做)
    modality = Column(String(20), nullable=True)            # text|image|audio|video|point_cloud
    annotation_method = Column(String(20), nullable=True)   # label|score|handwrite|rank|bbox2d|frame|cuboid3d|tracking3d
    config = Column(JSON, default=dict)                     # method params + field_mapping + rules + export_note + label source
    ai_assist = Column(Boolean, default=False)
    source_project_id = Column(Integer, ForeignKey("annotation_projects.id"), nullable=True)  # 从已标注任务重标注
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    template_id = Column(Integer, ForeignKey("annotation_templates.id"), nullable=True)
    status = Column(Enum(ProjectStatus), default=ProjectStatus.DRAFT, nullable=False)
    deadline = Column(DateTime(timezone=True), nullable=True)
    review_mode = Column(Enum(ReviewMode), default=ReviewMode.PRIMARY, nullable=False)
    progress_count = Column(Integer, default=0)
    total_count = Column(Integer, default=0)
    quality_kappa = Column(Float, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    dataset = relationship("Dataset", backref="projects")
    template = relationship("AnnotationTemplate", backref="projects")
    creator = relationship("User", backref="created_projects")


class AnnotationTemplate(Base):
    __tablename__ = "annotation_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    type = Column(String(50), nullable=False)
    description = Column(Text, nullable=True)
    config = Column(JSON, default=dict)
    labels = Column(JSON, default=list)
    shortcuts = Column(JSON, default=dict)
    guide_text = Column(Text, nullable=True)
    quality_dimensions = Column(JSON, default=list)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    creator = relationship("User", backref="templates")


class ProjectMember(Base):
    __tablename__ = "project_members"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("annotation_projects.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    role = Column(String(20), default="annotator")
    assigned_count = Column(Integer, default=0)
    completed_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    project = relationship("AnnotationProject", backref="members")
    user = relationship("User", backref="project_memberships")


class AnnotationTaskStatus(str, enum.Enum):
    # Three-stage pipeline: 标注 → 质检 → 审核
    #   PENDING/ANNOTATING → (annotator submits) → SUBMITTED
    #   SUBMITTED          → (质检 pass)          → QC_PASSED
    #   QC_PASSED          → (创建者审核 pass)     → REVIEWED  (terminal / 计入进度 / 可导出)
    # 质检或审核打回都回到 REJECTED（退回标注员，重提交回到 SUBMITTED）。
    PENDING = "pending"
    ANNOTATING = "annotating"
    SUBMITTED = "submitted"
    QC_PASSED = "qc_passed"   # 质检通过，待创建者审核
    REVIEWED = "reviewed"
    REJECTED = "rejected"


class AnnotationTask(Base):
    __tablename__ = "annotation_tasks"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("annotation_projects.id"), nullable=False)
    sample_id = Column(Integer, ForeignKey("dataset_samples.id"), nullable=False)
    annotator_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(Enum(AnnotationTaskStatus), default=AnnotationTaskStatus.PENDING, nullable=False)
    annotation_result = Column(JSON, default=dict)
    draft = Column(JSON, nullable=True)              # auto-saved draft (切换条目保留未提交内容)
    review_result = Column(JSON, default=dict)
    ai_suggestion = Column(JSON, default=dict)
    ai_confidence = Column(Float, nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    project = relationship("AnnotationProject", backref="tasks")
    sample = relationship("DatasetSample", backref="tasks")
    annotator = relationship("User", foreign_keys=[annotator_id], backref="assigned_tasks")
    reviewer = relationship("User", foreign_keys=[reviewer_id], backref="reviewed_tasks")


class ReviewRecord(Base):
    __tablename__ = "review_records"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("annotation_tasks.id"), nullable=False)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    review_stage = Column(String(20), nullable=False)
    result = Column(String(20), nullable=False)
    comment = Column(Text, nullable=True)
    reviewed_at = Column(DateTime(timezone=True), server_default=func.now())

    task = relationship("AnnotationTask", backref="reviews")
    reviewer = relationship("User", backref="reviews")
