from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.models.annotation import ProjectType, ProjectStatus, ReviewMode, AnnotationTaskStatus


class AnnotationTemplateBase(BaseModel):
    name: str
    type: str
    description: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    labels: Optional[List[Dict[str, Any]]] = None
    shortcuts: Optional[Dict[str, Any]] = None
    guide_text: Optional[str] = None
    quality_dimensions: Optional[List[str]] = None


class AnnotationTemplateCreate(AnnotationTemplateBase):
    pass


class AnnotationTemplateUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    labels: Optional[List[Dict[str, Any]]] = None
    shortcuts: Optional[Dict[str, Any]] = None
    guide_text: Optional[str] = None
    quality_dimensions: Optional[List[str]] = None


class AnnotationTemplateResponse(AnnotationTemplateBase):
    id: int
    created_by: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AnnotationProjectBase(BaseModel):
    name: str
    description: Optional[str] = None
    project_type: Optional[ProjectType] = None      # legacy, optional
    modality: Optional[str] = None                  # text|image|audio|video|point_cloud
    annotation_method: Optional[str] = None         # label|score|handwrite|rank|bbox2d|frame|cuboid3d|tracking3d
    config: Optional[Dict[str, Any]] = None         # method params + field_mapping + rules + export_note + label source
    ai_assist: bool = False
    source_project_id: Optional[int] = None         # 从已标注任务重标注
    dataset_id: int
    template_id: Optional[int] = None
    deadline: Optional[datetime] = None
    review_mode: ReviewMode = ReviewMode.PRIMARY


class AnnotationProjectCreate(AnnotationProjectBase):
    pass


class AnnotationProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[ProjectStatus] = None
    deadline: Optional[datetime] = None
    review_mode: Optional[ReviewMode] = None
    config: Optional[Dict[str, Any]] = None         # 创建者可修改规则/参数
    ai_assist: Optional[bool] = None


class AnnotationProjectResponse(AnnotationProjectBase):
    id: int
    status: ProjectStatus
    progress_count: int
    total_count: int
    quality_kappa: Optional[float] = None
    created_by: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    # ── 三级流程阶段（标注→质检→审核），由 list_projects 计算并附加 ──
    # stage: annotation | qc | audit | done | empty —— 决定进度列显示哪一阶段的进度
    pipeline_stage: Optional[str] = None
    stage_done: Optional[int] = None
    stage_total: Optional[int] = None

    class Config:
        from_attributes = True


class ProjectMemberBase(BaseModel):
    user_id: int
    role: str = "annotator"


class AssignSpec(BaseModel):
    user_id: int
    count: Optional[int] = None      # number of NEW tasks to assign now (annotators) / pool size for reviewers
    role: str = "annotator"
    sample_rate: Optional[int] = None  # 5-100; for QC: actual = max(1, count * sample_rate // 100)


class AssignRequest(BaseModel):
    assignments: Optional[List[AssignSpec]] = None


class ProjectMemberResponse(ProjectMemberBase):
    id: int
    project_id: int
    assigned_count: int
    completed_count: int
    created_at: datetime

    class Config:
        from_attributes = True


class AnnotationTaskBase(BaseModel):
    project_id: int
    sample_id: int
    annotator_id: int


class AnnotationTaskResponse(AnnotationTaskBase):
    id: int
    status: AnnotationTaskStatus
    annotation_result: Optional[Dict[str, Any]] = None
    review_result: Optional[Dict[str, Any]] = None
    ai_suggestion: Optional[Dict[str, Any]] = None
    ai_confidence: Optional[float] = None
    submitted_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    reviewer_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AnnotationSubmit(BaseModel):
    task_id: int
    annotation_result: Dict[str, Any]


class DraftSave(BaseModel):
    task_id: int
    draft: Dict[str, Any]


class AISuggestRequest(BaseModel):
    task_id: int


class AnnotationReview(BaseModel):
    task_id: int
    result: str
    comment: Optional[str] = None


class WorkspaceQueueItem(BaseModel):
    task_id: int
    sample_id: int
    sample_data: Dict[str, Any]
    modality: str
    annotation_method: str
    config: Optional[Dict[str, Any]] = None
    rules: Optional[str] = None
    ai_assist: bool = False
    annotation_result: Optional[Dict[str, Any]] = None
    draft: Optional[Dict[str, Any]] = None
    ai_suggestion: Optional[Dict[str, Any]] = None
    status: Optional[str] = None


class BatchConfirm(BaseModel):
    batch_number: int
    # QC: "pass" | "reject"
    # 审核(audit): "pass" | "reject_annotate"(打回重标) | "reject_qc"(打回重质检)
    #   兼容旧值 "reject" == "reject_annotate"
    action: str
    comment: Optional[str] = None


class ReviewQueueItem(BaseModel):
    task_id: int
    sample_id: int
    sample_data: Dict[str, Any]
    annotation_result: Dict[str, Any]
    annotator_id: int
    annotator_name: str
    submitted_at: datetime
