from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime
from app.database import get_db
from app.models.user import User
from app.models.evaluation import EvaluationTask, EvalReport, ModelVersion
from app.schemas.evaluation import (
    EvaluationTaskCreate, EvaluationTaskUpdate, EvaluationTaskResponse,
    EvalReportResponse,
    ModelVersionCreate, ModelVersionUpdate, ModelVersionResponse,
    ModelCompareRequest
)
from app.dependencies import get_current_user
from app.utils.validators import validated_search

router = APIRouter(prefix="/api/evaluation", tags=["模型评测"])


# ---- 评测任务 ----

@router.get("/evaluations", response_model=List[EvaluationTaskResponse])
def list_evaluations(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(EvaluationTask)
    if current_user.role.value not in ("admin", "project_manager"):
        query = query.filter(EvaluationTask.created_by == current_user.id)
    if status_filter:
        query = query.filter(EvaluationTask.status == status_filter)
    evaluations = query.order_by(EvaluationTask.created_at.desc()).offset(skip).limit(limit).all()
    return evaluations


@router.post("/evaluations", response_model=EvaluationTaskResponse)
def create_evaluation(
    eval_data: EvaluationTaskCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    db_eval = EvaluationTask(
        **eval_data.dict(),
        created_by=current_user.id,
        status="pending"
    )
    db.add(db_eval)
    db.commit()
    db.refresh(db_eval)
    return db_eval


@router.post("/evaluations/compare")
def compare_evaluations(
    compare_data: ModelCompareRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    evaluations = db.query(EvaluationTask).filter(
        EvaluationTask.id.in_(compare_data.evaluation_ids)
    ).all()

    if len(evaluations) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least 2 evaluations required for comparison"
        )

    comparison = []
    for ev in evaluations:
        comparison.append({
            "id": ev.id,
            "name": ev.name,
            "model_name": ev.model_name,
            "model_version": ev.model_version,
            "overall_score": ev.overall_score,
            "metrics": ev.metrics,
            "status": ev.status
        })

    return {"comparison": comparison}


@router.get("/evaluations/metrics")
def list_metrics():
    return {
        "metrics": [
            {"key": "accuracy", "name": "准确率", "description": "分类正确的比例"},
            {"key": "precision", "name": "精确率", "description": "预测为正例中实际为正例的比例"},
            {"key": "recall", "name": "召回率", "description": "实际正例中被正确预测的比例"},
            {"key": "f1", "name": "F1分数", "description": "精确率和召回率的调和平均"},
            {"key": "bleu", "name": "BLEU", "description": "机器翻译评估指标"},
            {"key": "rouge", "name": "ROUGE", "description": "文本摘要评估指标"},
            {"key": "bertscore", "name": "BERTScore", "description": "基于BERT的语义相似度"},
            {"key": "map", "name": "mAP", "description": "目标检测平均精度"},
            {"key": "iou", "name": "IoU", "description": "交并比，用于分割评估"},
            {"key": "wer", "name": "WER", "description": "词错误率，用于语音识别"},
        ]
    }


@router.get("/evaluations/{eval_id}", response_model=EvaluationTaskResponse)
def get_evaluation(
    eval_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    evaluation = db.query(EvaluationTask).filter(EvaluationTask.id == eval_id).first()
    if not evaluation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found")
    return evaluation


def _check_eval_owner(evaluation: EvaluationTask, current_user: User):
    if evaluation.created_by != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to modify this evaluation"
        )


@router.put("/evaluations/{eval_id}", response_model=EvaluationTaskResponse)
def update_evaluation(
    eval_id: int,
    eval_data: EvaluationTaskUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    evaluation = db.query(EvaluationTask).filter(EvaluationTask.id == eval_id).first()
    if not evaluation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found")
    _check_eval_owner(evaluation, current_user)

    update_data = eval_data.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(evaluation, field, value)

    if eval_data.status == "completed":
        evaluation.completed_at = datetime.utcnow()

    db.commit()
    db.refresh(evaluation)
    return evaluation


@router.post("/evaluations/{eval_id}/run")
def run_evaluation(
    eval_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    evaluation = db.query(EvaluationTask).filter(EvaluationTask.id == eval_id).first()
    if not evaluation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found")
    _check_eval_owner(evaluation, current_user)

    if evaluation.status not in ("pending", "failed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot run evaluation in '{evaluation.status}' status"
        )

    evaluation.status = "running"
    db.commit()
    # NOTE: No background worker is connected yet. The status is set to "running"
    # so the user can proceed with manual evaluation and call /complete when done.
    # A future Celery/background integration would trigger actual computation here.
    return {
        "message": "Evaluation marked as running — submit results via the complete endpoint when finished",
        "eval_id": eval_id,
        "status": "running",
    }


@router.post("/evaluations/{eval_id}/complete")
def complete_evaluation(
    eval_id: int,
    result_data: EvaluationTaskUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    evaluation = db.query(EvaluationTask).filter(EvaluationTask.id == eval_id).first()
    if not evaluation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found")
    _check_eval_owner(evaluation, current_user)

    if evaluation.status != "running":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Evaluation is not running"
        )

    update_data = result_data.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(evaluation, field, value)
    evaluation.status = "completed"
    evaluation.completed_at = datetime.utcnow()
    db.commit()
    db.refresh(evaluation)
    return evaluation


@router.get("/evaluations/{eval_id}/report", response_model=List[EvalReportResponse])
def get_report(
    eval_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    evaluation = db.query(EvaluationTask).filter(EvaluationTask.id == eval_id).first()
    if not evaluation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found")

    reports = db.query(EvalReport).filter(EvalReport.evaluation_id == eval_id).all()
    return reports


# ---- 模型注册 ----

@router.get("/models", response_model=List[ModelVersionResponse])
def list_models(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Depends(validated_search),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(ModelVersion)
    if status_filter:
        query = query.filter(ModelVersion.status == status_filter)
    if search:
        query = query.filter(ModelVersion.model_name.ilike(f"%{search}%"))
    models = query.order_by(ModelVersion.created_at.desc()).offset(skip).limit(limit).all()
    return models


@router.post("/models", response_model=ModelVersionResponse)
def register_model(
    model_data: ModelVersionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    db_model = ModelVersion(
        **model_data.dict(),
        created_by=current_user.id,
        status="registered"
    )
    db.add(db_model)
    db.commit()
    db.refresh(db_model)
    return db_model


@router.get("/models/{model_id}", response_model=ModelVersionResponse)
def get_model(
    model_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return model


def _check_model_owner(model: ModelVersion, current_user: User):
    if model.created_by != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to modify this model"
        )


@router.put("/models/{model_id}", response_model=ModelVersionResponse)
def update_model(
    model_id: int,
    model_data: ModelVersionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    _check_model_owner(model, current_user)

    update_data = model_data.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(model, field, value)

    db.commit()
    db.refresh(model)
    return model


@router.post("/models/{model_id}/deploy")
def deploy_model(
    model_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    _check_model_owner(model, current_user)

    model.status = "deployed"
    model.deployed_at = datetime.utcnow()
    db.commit()

    return {"message": "Model deployed successfully", "model_id": model_id}


@router.post("/models/{model_id}/offline")
def offline_model(
    model_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    _check_model_owner(model, current_user)

    model.status = "offline"
    db.commit()

    return {"message": "Model offline successfully", "model_id": model_id}
