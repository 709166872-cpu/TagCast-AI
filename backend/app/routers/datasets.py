from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File, Request
from sqlalchemy.orm import Session
from typing import List, Optional
import csv
import io
import json
import logging
import os
import re
import uuid
from datetime import datetime

logger = logging.getLogger(__name__)
from app.database import get_db
from app.models.user import User
from app.models.dataset import Dataset, DatasetVersion, DatasetSample, DatasetFile, DatasetStatus, DatasetSourceType
from app.schemas.dataset import DatasetCreate, DatasetUpdate, DatasetResponse, DatasetListResponse, DatasetVersionCreate, DatasetVersionResponse, DatasetSampleResponse, DatasetFileResponse
from app.dependencies import get_current_user
from app.config import get_settings
from app.utils.validators import validated_search
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/datasets", tags=["数据集管理"])
settings = get_settings()

_MAGIC_BYTES = {
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".png": [b"\x89PNG"],
    ".gif": [b"GIF87a", b"GIF89a"],
    ".bmp": [b"BM"],
    ".webp": [b"RIFF"],
    ".pdf": [b"%PDF"],
    ".mp3": [b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"ID3"],
    ".wav": [b"RIFF"],
    ".flac": [b"fLaC"],
    ".ogg": [b"OggS"],
    ".mp4": [b"\x00\x00\x00\x18ftypmp4", b"\x00\x00\x00\x1cftypisom", b"\x00\x00\x00"],
    ".avi": [b"RIFF"],
    ".mkv": [b"\x1a\x45\xdf\xa3"],
}


def _validate_file_magic(file_path: str, ext: str) -> bool:
    signatures = _MAGIC_BYTES.get(ext)
    if signatures is None:
        return True
    with open(file_path, "rb") as f:
        header = f.read(16)
    return any(header.startswith(sig) for sig in signatures)


def _delete_dependent_projects(db: Session, dataset_id: int) -> None:
    """Remove annotation projects (and their tasks/reviews/members) that
    reference a dataset, so the dataset can be deleted without FK violations."""
    from app.models.annotation import AnnotationProject, AnnotationTask, ReviewRecord, ProjectMember

    proj_ids = [p[0] for p in db.query(AnnotationProject.id).filter(
        AnnotationProject.dataset_id == dataset_id
    ).all()]
    if not proj_ids:
        return
    task_ids = [t[0] for t in db.query(AnnotationTask.id).filter(
        AnnotationTask.project_id.in_(proj_ids)
    ).all()]
    if task_ids:
        db.query(ReviewRecord).filter(ReviewRecord.task_id.in_(task_ids)).delete(synchronize_session=False)
    db.query(AnnotationTask).filter(AnnotationTask.project_id.in_(proj_ids)).delete(synchronize_session=False)
    db.query(ProjectMember).filter(ProjectMember.project_id.in_(proj_ids)).delete(synchronize_session=False)
    # Clear any self-referential source_project_id links pointing at these projects
    db.query(AnnotationProject).filter(
        AnnotationProject.source_project_id.in_(proj_ids)
    ).update({AnnotationProject.source_project_id: None}, synchronize_session=False)
    db.query(AnnotationProject).filter(AnnotationProject.id.in_(proj_ids)).delete(synchronize_session=False)


@router.get("", response_model=DatasetListResponse)
def list_datasets(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    type: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = Depends(validated_search),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Dataset)
    
    if type:
        query = query.filter(Dataset.type == type)
    if status:
        query = query.filter(Dataset.status == status)
    if search:
        query = query.filter(
            (Dataset.name.ilike(f"%{search}%")) | 
            (Dataset.description.ilike(f"%{search}%"))
        )
    
    total = query.count()
    datasets = query.offset(skip).limit(limit).all()
    
    return {"total": total, "items": datasets}


@router.post("", response_model=DatasetResponse)
def create_dataset(
    dataset_data: DatasetCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    db_dataset = Dataset(
        **dataset_data.dict(),
        owner_id=current_user.id,
        status=DatasetStatus.PENDING
    )
    db.add(db_dataset)
    db.commit()
    db.refresh(db_dataset)
    return db_dataset


@router.get("/{dataset_id}", response_model=DatasetResponse)
def get_dataset(
    dataset_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found"
        )
    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view this dataset"
        )
    return dataset


@router.put("/{dataset_id}", response_model=DatasetResponse)
def update_dataset(
    dataset_id: int,
    dataset_data: DatasetUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found"
        )
    
    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to update this dataset"
        )
    
    update_data = dataset_data.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(dataset, field, value)
    
    dataset.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(dataset)
    return dataset


@router.delete("/{dataset_id}")
def delete_dataset(
    dataset_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found"
        )

    if dataset.owner_id != current_user.id and current_user.role.value not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to delete this dataset"
        )

    try:
        # Cascade-delete annotation projects that reference this dataset (and
        # their tasks / reviews / members), otherwise the FK would block deletion.
        _delete_dependent_projects(db, dataset_id)
        db.query(DatasetSample).filter(DatasetSample.dataset_id == dataset_id).delete()
        db.query(DatasetFile).filter(DatasetFile.dataset_id == dataset_id).delete()
        db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id).delete()
        db.delete(dataset)
        db.flush()

        upload_dir = os.path.join(settings.UPLOAD_DIR, str(dataset_id))
        db.commit()
    except Exception:
        db.rollback()
        raise

    if os.path.isdir(upload_dir):
        import shutil
        shutil.rmtree(upload_dir, ignore_errors=True)

    return {"message": "Dataset deleted successfully"}


@router.post("/{dataset_id}/upload")
@limiter.limit(settings.RATE_LIMIT_UPLOAD)
def upload_file(
    request: Request,
    dataset_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found"
        )

    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to upload to this dataset"
        )

    original_filename = os.path.basename(file.filename or "unknown")
    ext = os.path.splitext(original_filename)[1].lower()
    if ext not in settings.ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的文件类型: {ext}，允许的类型: {', '.join(settings.ALLOWED_UPLOAD_EXTENSIONS)}"
        )

    # Enforce file type matches dataset type
    ds_type = dataset.type.value if dataset.type else None
    type_ext_map = settings.TYPE_EXTENSION_MAP
    if ds_type and ds_type in type_ext_map:
        allowed_for_type = type_ext_map[ds_type]
        if ext not in allowed_for_type:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"数据集类型为「{ds_type}」，不支持 {ext} 格式文件。"
                       f"允许的格式: {', '.join(allowed_for_type)}"
            )

    file.file.seek(0, 2)
    declared_size = file.file.tell()
    file.file.seek(0)
    if declared_size > settings.MAX_UPLOAD_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"文件大小超过限制 ({settings.MAX_UPLOAD_FILE_SIZE // 1048576}MB)"
        )

    safe_filename = f"{uuid.uuid4().hex}{ext}"

    upload_dir = os.path.join(settings.UPLOAD_DIR, str(dataset_id))
    os.makedirs(upload_dir, exist_ok=True)

    file_path = os.path.join(upload_dir, safe_filename)
    file_size = 0
    with open(file_path, "wb") as buffer:
        while chunk := file.file.read(8192):
            file_size += len(chunk)
            if file_size > settings.MAX_UPLOAD_FILE_SIZE:
                buffer.close()
                os.remove(file_path)
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"文件大小超过限制 ({settings.MAX_UPLOAD_FILE_SIZE // 1048576}MB)"
                )
            buffer.write(chunk)

    if not _validate_file_magic(file_path, ext):
        os.remove(file_path)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="文件内容与扩展名不匹配，疑似伪装文件"
        )

    db_file = DatasetFile(
        dataset_id=dataset_id,
        filename=original_filename,
        file_path=file_path,
        file_size=file_size,
        file_type=file.content_type
    )
    db.add(db_file)

    try:
        sample_count = _parse_file_to_samples(db, dataset, db_file, file_path)
        dataset.storage_size = (dataset.storage_size or 0) + file_size
        db.commit()
        db.refresh(db_file)
    except Exception:
        db.rollback()
        # Clean up the orphaned file on disk
        try:
            os.remove(file_path)
        except OSError:
            logger.warning(f"Failed to clean up orphaned file: {file_path}")
        raise

    return {
        "id": db_file.id,
        "filename": db_file.filename,
        "file_size": db_file.file_size,
        "file_type": db_file.file_type,
        "samples_created": sample_count
    }


_MAX_ROWS_PER_FILE = 500_000
_MAX_JSON_SIZE_BYTES = 200 * 1024 * 1024  # 200MB


def _is_record_list(v) -> bool:
    return isinstance(v, list) and len(v) > 0 and isinstance(v[0], dict)


def _unwrap_wrapper(d):
    """If a dict is a single-key wrapper around a list of record-dicts
    (e.g. {"dialogue_library": [ {...}, {...} ]}), return that inner list.
    Otherwise return None (the dict is itself a record)."""
    if isinstance(d, dict) and len(d) == 1:
        val = next(iter(d.values()))
        if _is_record_list(val):
            return val
    return None


def _json_to_flat_items(data, _depth: int = 0) -> list:
    """Flatten a parsed JSON value into a list of record dicts for sample creation.

    Handles arbitrarily-wrapped exports, e.g.:
      [ {"dialogue_library": [ {fields…}, … ]} ]   → the inner field dicts
      {"dialogue_library": [ {fields…}, … ]}        → the inner field dicts
      [ {fields…}, {fields…} ]                       → as-is
      {fields…}                                      → single record
    Single-key wrapper dicts are unwrapped recursively; multi-key dicts are
    treated as real records (kept intact)."""
    if _depth > 6:
        return [data] if isinstance(data, dict) else [{"value": data}]

    if isinstance(data, list):
        out = []
        for item in data:
            if isinstance(item, dict):
                inner = _unwrap_wrapper(item)
                if inner is not None:
                    out.extend(_json_to_flat_items(inner, _depth + 1))
                else:
                    out.append(item)
            else:
                out.append({"value": item})
        return out

    if isinstance(data, dict):
        inner = _unwrap_wrapper(data)
        if inner is not None:
            return _json_to_flat_items(inner, _depth + 1)
        return [data]

    return [{"value": data}]


def _extract_json_records(content: str, limit: int) -> list:
    """Tolerantly extract JSON records from text that may be malformed JSON —
    handles missing commas between objects, concatenated arrays, stray
    separators, etc. by scanning for individual JSON values with raw_decode."""
    decoder = json.JSONDecoder()
    i, n = 0, len(content)
    out = []
    while i < n and len(out) < limit:
        ch = content[i]
        if ch in " \t\r\n,[]":   # skip whitespace / array separators between records
            i += 1
            continue
        if ch in "{[":
            try:
                obj, end = decoder.raw_decode(content, i)
            except (json.JSONDecodeError, ValueError):
                i += 1
                continue
            out.extend(_json_to_flat_items(obj))
            i = end
        else:
            i += 1   # skip any non-JSON garbage between records
    return out


def _load_records_from_text(content: str, limit: int) -> list:
    """Parse a JSON-ish text blob into record dicts. Tries a strict whole-file
    parse first (fast path), then falls back to tolerant extraction for
    malformed/concatenated content. Returns [] if nothing parseable."""
    try:
        data = json.loads(content)
        return _json_to_flat_items(data)[:limit]
    except (json.JSONDecodeError, ValueError):
        pass
    return _extract_json_records(content, limit)


def _parse_file_to_samples(db: Session, dataset: Dataset, db_file: DatasetFile, file_path: str) -> int:
    ext = os.path.splitext(file_path)[1].lower()
    current_max = db.query(DatasetSample).filter(
        DatasetSample.dataset_id == dataset.id
    ).count()
    samples = []

    try:
        if ext == ".jsonl":
            with open(file_path, "r", encoding="utf-8") as f:
                for i, line in enumerate(f):
                    if len(samples) >= _MAX_ROWS_PER_FILE:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    raw_data = json.loads(line)
                    samples.append(DatasetSample(
                        dataset_id=dataset.id,
                        sample_index=current_max + len(samples) + 1,
                        raw_data=raw_data
                    ))

        elif ext == ".json":
            file_size = os.path.getsize(file_path)
            if file_size > _MAX_JSON_SIZE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"JSON 文件过大 ({file_size // 1048576}MB)，最大支持 {_MAX_JSON_SIZE_BYTES // 1048576}MB"
                )
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            for item in _load_records_from_text(content, _MAX_ROWS_PER_FILE):
                samples.append(DatasetSample(
                    dataset_id=dataset.id,
                    sample_index=current_max + len(samples) + 1,
                    raw_data=item if isinstance(item, dict) else {"value": item}
                ))

        elif ext == ".csv":
            with open(file_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if len(samples) >= _MAX_ROWS_PER_FILE:
                        break
                    samples.append(DatasetSample(
                        dataset_id=dataset.id,
                        sample_index=current_max + len(samples) + 1,
                        raw_data=dict(row)
                    ))

        elif ext == ".xlsx":
            try:
                import openpyxl
            except ImportError:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="xlsx 解析需要 openpyxl 库，请安装: pip install openpyxl"
                )
            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)
            headers = next(rows_iter, None)
            if headers:
                headers = [str(h) if h else f"col_{i}" for i, h in enumerate(headers)]
                for row_vals in rows_iter:
                    if len(samples) >= _MAX_ROWS_PER_FILE:
                        break
                    row_data = {headers[j]: (v if v is not None else "") for j, v in enumerate(row_vals) if j < len(headers)}
                    samples.append(DatasetSample(
                        dataset_id=dataset.id,
                        sample_index=current_max + len(samples) + 1,
                        raw_data=row_data
                    ))
            wb.close()

        elif ext == ".txt":
            # Per 产品修改方案: txt 内容格式应符合 JSON 规则。
            # Try to parse the whole file as JSON (tolerant of nesting and even
            # malformed/missing-comma exports). Only if NO JSON records are
            # recoverable do we fall back to line-by-line plain text.
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            records = _load_records_from_text(content, _MAX_ROWS_PER_FILE)
            if records:
                for item in records:
                    samples.append(DatasetSample(
                        dataset_id=dataset.id,
                        sample_index=current_max + len(samples) + 1,
                        raw_data=item if isinstance(item, dict) else {"text": item}
                    ))
            else:
                for line in content.split("\n"):
                    if len(samples) >= _MAX_ROWS_PER_FILE:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    samples.append(DatasetSample(
                        dataset_id=dataset.id,
                        sample_index=current_max + len(samples) + 1,
                        raw_data={"text": line}
                    ))

        elif ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"):
            relative_path = f"/uploads/{dataset.id}/{os.path.basename(file_path)}"
            samples.append(DatasetSample(
                dataset_id=dataset.id,
                sample_index=current_max + 1,
                raw_data={"filename": db_file.filename, "url": relative_path, "type": "image"}
            ))

        elif ext in (".wav", ".mp3", ".flac", ".ogg", ".m4a"):
            relative_path = f"/uploads/{dataset.id}/{os.path.basename(file_path)}"
            samples.append(DatasetSample(
                dataset_id=dataset.id,
                sample_index=current_max + 1,
                raw_data={"filename": db_file.filename, "url": relative_path, "type": "audio"}
            ))

        elif ext in (".mp4", ".mov", ".avi", ".mkv"):
            relative_path = f"/uploads/{dataset.id}/{os.path.basename(file_path)}"
            samples.append(DatasetSample(
                dataset_id=dataset.id,
                sample_index=current_max + 1,
                raw_data={"filename": db_file.filename, "url": relative_path, "type": "video"}
            ))

        elif ext in (".pcd", ".obj", ".ply", ".stl", ".xyz", ".fbx"):
            relative_path = f"/uploads/{dataset.id}/{os.path.basename(file_path)}"
            samples.append(DatasetSample(
                dataset_id=dataset.id,
                sample_index=current_max + 1,
                raw_data={
                    "filename": db_file.filename,
                    "url": relative_path,
                    "type": "3d",
                }
            ))

    except Exception as e:
        logger.error(f"Failed to parse file {file_path}: {e}")
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"文件解析失败: {type(e).__name__} - {e}"
        )

    if samples:
        db.add_all(samples)
        dataset.sample_count = (dataset.sample_count or 0) + len(samples)
        # NOTE: do NOT commit here — the caller (upload_file) owns the transaction
        db.flush()

    return len(samples)


@router.get("/{dataset_id}/preview")
def preview_dataset(
    dataset_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found"
        )
    if dataset.owner_id != current_user.id and current_user.role.value not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view this dataset"
        )

    total = db.query(DatasetSample).filter(DatasetSample.dataset_id == dataset_id).count()
    samples = db.query(DatasetSample).filter(
        DatasetSample.dataset_id == dataset_id
    ).order_by(DatasetSample.sample_index).offset(skip).limit(limit).all()

    return {
        "dataset": dataset,
        "samples": samples,
        "total_samples": total,
    }


@router.get("/{dataset_id}/versions", response_model=List[DatasetVersionResponse])
def list_versions(
    dataset_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")
    versions = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id).all()
    return versions


@router.post("/{dataset_id}/versions", response_model=DatasetVersionResponse)
def create_version(
    dataset_id: int,
    version_data: DatasetVersionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    existing = db.query(DatasetVersion).filter(
        DatasetVersion.dataset_id == dataset_id,
        DatasetVersion.version == version_data.version
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Version already exists")

    db_version = DatasetVersion(
        dataset_id=dataset_id,
        version=version_data.version,
        description=version_data.description,
        sample_count=dataset.sample_count or 0,
        created_by=current_user.id
    )
    db.add(db_version)

    dataset.version = version_data.version
    db.commit()
    db.refresh(db_version)
    return db_version


@router.post("/{dataset_id}/versions/{version_id}/rollback")
def rollback_version(
    dataset_id: int,
    version_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    version = db.query(DatasetVersion).filter(
        DatasetVersion.id == version_id,
        DatasetVersion.dataset_id == dataset_id
    ).first()
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")

    dataset.version = version.version
    dataset.sample_count = version.sample_count
    db.commit()

    return {
        "message": f"Switched version label to {version.version}",
        "version": version.version,
        "note": "This changes the version label and sample_count metadata only. "
                "Actual sample data is not modified — full snapshot rollback is not yet supported.",
    }


@router.get("/{dataset_id}/stats")
def get_dataset_stats(
    dataset_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found"
        )
    if dataset.owner_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view this dataset"
        )

    total_samples = db.query(DatasetSample).filter(DatasetSample.dataset_id == dataset_id).count()
    annotated_samples = db.query(DatasetSample).filter(
        DatasetSample.dataset_id == dataset_id,
        DatasetSample.annotation_status == "completed"
    ).count()
    
    return {
        "dataset_id": dataset_id,
        "total_samples": total_samples,
        "annotated_samples": annotated_samples,
        "annotation_progress": (annotated_samples / total_samples * 100) if total_samples > 0 else 0,
        "storage_size": dataset.storage_size,
        "file_count": db.query(DatasetFile).filter(DatasetFile.dataset_id == dataset_id).count()
    }


# ---- 数据导出 ----

@router.get("/{dataset_id}/export")
def export_dataset(
    dataset_id: int,
    format: str = Query("jsonl", pattern="^(jsonl|json|csv)$"),
    include_notes: Optional[bool] = None,
    only_reviewed: bool = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from fastapi.responses import StreamingResponse
    from app.models.annotation import AnnotationTask, AnnotationTaskStatus, AnnotationProject

    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    # 授权：数据集所有者、管理员，或在该数据集上创建过标注项目的人（项目创建者可导出成果）
    authorized = (
        dataset.owner_id == current_user.id
        or current_user.role.value in ("admin", "super_admin")
    )
    if not authorized:
        authorized = db.query(AnnotationProject.id).filter(
            AnnotationProject.dataset_id == dataset_id,
            AnnotationProject.created_by == current_user.id,
        ).first() is not None
    if not authorized:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    # 备注导出开关：显式 include_notes 优先，否则取项目 config.export_note（默认保留）。
    proj = db.query(AnnotationProject).filter(
        AnnotationProject.dataset_id == dataset_id
    ).order_by(AnnotationProject.id.desc()).first()
    export_note = True
    if proj and isinstance(proj.config, dict):
        export_note = proj.config.get("export_note", True)
    if include_notes is not None:
        export_note = include_notes

    def _strip_notes(obj):
        if isinstance(obj, dict):
            return {k: _strip_notes(v) for k, v in obj.items() if k != "note"}
        if isinstance(obj, list):
            return [_strip_notes(v) for v in obj]
        return obj

    _BATCH_SIZE = 1000

    def _iter_records():
        """Stream (sample, annotation) records in batches to bound memory."""
        offset = 0
        join_cond = (AnnotationTask.sample_id == DatasetSample.id)
        if only_reviewed:
            join_cond = join_cond & (AnnotationTask.status == AnnotationTaskStatus.REVIEWED)
        while True:
            rows = (
                db.query(DatasetSample, AnnotationTask.annotation_result)
                .outerjoin(AnnotationTask, join_cond)
                .filter(DatasetSample.dataset_id == dataset_id)
                .order_by(DatasetSample.sample_index)
                .offset(offset)
                .limit(_BATCH_SIZE)
                .all()
            )
            if not rows:
                break
            for sample, annotation_result in rows:
                ann = annotation_result
                if ann and not export_note:
                    ann = _strip_notes(ann)
                yield {
                    "id": sample.id,
                    "index": sample.sample_index,
                    "data": sample.raw_data,
                    "annotation": ann,
                    "status": sample.annotation_status,
                }
            if len(rows) < _BATCH_SIZE:
                break
            offset += _BATCH_SIZE

    def _content_disposition(ext: str) -> str:
        """Build a latin-1-safe Content-Disposition. HTTP header values must be
        latin-1, but dataset names may contain non-latin chars (e.g. Chinese), so
        we use an ASCII fallback filename plus RFC 5987 filename* for the real name."""
        from urllib.parse import quote
        real = f"{(dataset.name or 'dataset')}_export.{ext}"
        ascii_fallback = f"export.{ext}"
        return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(real)}"

    if format == "json":
        def generate_json():
            yield "[\n"
            first = True
            for record in _iter_records():
                yield ("" if first else ",\n") + json.dumps(record, ensure_ascii=False)
                first = False
            yield "\n]\n"
        return StreamingResponse(
            generate_json(), media_type="application/json",
            headers={"Content-Disposition": _content_disposition("json")},
        )

    if format == "csv":
        import csv as _csv
        import io as _io

        def _flatten_annotation(ann):
            """Render an annotation result as a compact human-readable cell value."""
            if not ann:
                return ""
            if isinstance(ann, dict):
                t = ann.get("type")
                if t == "label":
                    return ", ".join(ann.get("labels") or [])
                if t == "handwrite":
                    f = ann.get("fields") or ({"text": ann["text"]} if ann.get("text") else {})
                    return " | ".join(f"{k}: {v}" for k, v in f.items())
                if t == "rank":
                    if ann.get("best"):
                        return f"best: {ann['best']}"
                    return " > ".join(ann.get("order") or [])
                return json.dumps(ann, ensure_ascii=False)
            return str(ann)

        def generate_csv():
            buf = _io.StringIO()
            writer = _csv.writer(buf)
            writer.writerow(["id", "index", "data", "annotation", "status"])
            yield buf.getvalue(); buf.seek(0); buf.truncate(0)
            for record in _iter_records():
                writer.writerow([
                    record["id"], record["index"],
                    json.dumps(record["data"], ensure_ascii=False),
                    _flatten_annotation(record["annotation"]),
                    record["status"],
                ])
                yield buf.getvalue(); buf.seek(0); buf.truncate(0)
        return StreamingResponse(
            generate_csv(), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": _content_disposition("csv")},
        )

    # default: jsonl
    def generate_jsonl():
        for record in _iter_records():
            yield json.dumps(record, ensure_ascii=False) + "\n"
    return StreamingResponse(
        generate_jsonl(),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": _content_disposition("jsonl")}
    )


# ---- 批量操作 ----

@router.post("/batch/delete")
def batch_delete_datasets(
    dataset_ids: List[int],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    datasets = db.query(Dataset).filter(Dataset.id.in_(dataset_ids)).all()
    deleted = []
    dirs_to_remove = []

    try:
        for dataset in datasets:
            if dataset.owner_id != current_user.id and current_user.role.value not in ("admin", "super_admin"):
                continue
            _delete_dependent_projects(db, dataset.id)
            db.query(DatasetSample).filter(DatasetSample.dataset_id == dataset.id).delete()
            db.query(DatasetFile).filter(DatasetFile.dataset_id == dataset.id).delete()
            db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset.id).delete()
            db.delete(dataset)
            deleted.append(dataset.id)
            dirs_to_remove.append(os.path.join(settings.UPLOAD_DIR, str(dataset.id)))

        db.commit()
    except Exception:
        db.rollback()
        raise

    import shutil
    for d in dirs_to_remove:
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)

    return {"message": f"Deleted {len(deleted)} datasets", "deleted_ids": deleted}
