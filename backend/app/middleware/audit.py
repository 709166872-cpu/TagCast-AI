import atexit
import logging
import time
import threading
from queue import Queue, Empty, Full
from typing import Optional

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.database import SessionLocal
from app.models.system import OperationLog
from app.utils.security import decode_token

logger = logging.getLogger(__name__)

_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Security-relevant status codes that should always be logged
_SECURITY_STATUSES = {401, 403, 429}

_RESOURCE_MAP = {
    "/api/auth": "auth",
    "/api/users": "user",
    "/api/datasets": "dataset",
    "/api/annotation/projects": "annotation_project",
    "/api/annotation/templates": "annotation_template",
    "/api/annotation/workspace": "annotation_task",
    "/api/annotation/review": "annotation_review",
    "/api/annotation/audit": "annotation_review",
    "/api/evaluation": "evaluation",
    "/api/system": "system",
    "/api/teams": "team",
    "/api/labels": "label",
    "/api/super-admin": "super_admin",
}

_ACTION_MAP = {
    "POST": "create",
    "PUT": "update",
    "PATCH": "update",
    "DELETE": "delete",
}

_audit_queue: Queue = Queue(maxsize=10000)
_BATCH_SIZE = 50
_FLUSH_INTERVAL = 2.0
_shutdown_event = threading.Event()


def _flush_batch(batch: list):
    """Write a batch of audit entries to the database."""
    if not batch:
        return
    try:
        db = SessionLocal()
        try:
            for entry_data in batch:
                db.add(OperationLog(**entry_data))
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.error(f"Failed to write {len(batch)} audit logs: {e}")


def _audit_worker():
    while not _shutdown_event.is_set():
        batch = []
        try:
            item = _audit_queue.get(timeout=_FLUSH_INTERVAL)
            batch.append(item)
        except Empty:
            pass

        while len(batch) < _BATCH_SIZE:
            try:
                batch.append(_audit_queue.get_nowait())
            except Empty:
                break

        _flush_batch(batch)

    # Drain remaining items on shutdown
    remaining = []
    while not _audit_queue.empty():
        try:
            remaining.append(_audit_queue.get_nowait())
        except Empty:
            break
    _flush_batch(remaining)
    if remaining:
        logger.info(f"Flushed {len(remaining)} audit log entries on shutdown")


_worker_thread = threading.Thread(target=_audit_worker, daemon=True, name="audit-worker")
_worker_thread.start()


def _shutdown_audit():
    """Signal the worker to drain the queue and exit."""
    _shutdown_event.set()
    _worker_thread.join(timeout=5.0)


atexit.register(_shutdown_audit)


def _extract_user_id(request: Request) -> Optional[int]:
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:]
    payload = decode_token(token)
    if payload and payload.get("type") == "access":
        try:
            return int(payload["sub"])
        except (KeyError, ValueError, TypeError):
            pass
    return None


def _match_resource(path: str) -> Optional[str]:
    for prefix, resource in _RESOURCE_MAP.items():
        if path.startswith(prefix):
            return resource
    return None


def _extract_resource_id(path: str) -> Optional[int]:
    parts = path.rstrip("/").split("/")
    for part in reversed(parts):
        if part.isdigit():
            return int(part)
    return None


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.method not in _WRITE_METHODS:
            return await call_next(request)

        path = request.url.path
        resource_type = _match_resource(path)
        if resource_type is None:
            return await call_next(request)

        user_id = _extract_user_id(request)
        start = time.time()
        response = await call_next(request)
        duration_ms = int((time.time() - start) * 1000)

        # Log successful writes AND security-relevant failures (401/403/429)
        should_log = (
            response.status_code < 400
            or response.status_code in _SECURITY_STATUSES
        )
        if should_log:
            client_ip = request.client.host if request.client else None
            action = _ACTION_MAP.get(request.method, request.method.lower())
            if response.status_code in _SECURITY_STATUSES:
                action = f"{action}_denied"

            entry_data = dict(
                user_id=user_id,
                action=action,
                resource_type=resource_type,
                resource_id=_extract_resource_id(path),
                detail={
                    "method": request.method,
                    "path": path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
                ip_address=client_ip,
            )
            try:
                _audit_queue.put_nowait(entry_data)
            except Full:
                logger.error(
                    f"Audit queue full — dropping entry: "
                    f"user={user_id} action={action} path={path} status={response.status_code}"
                )

        return response
