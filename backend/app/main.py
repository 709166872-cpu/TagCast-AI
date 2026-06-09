import logging
import os
import traceback

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from app.database import engine, Base, ensure_annotation_schema
import app.models  # noqa: F401
from app.routers import auth, users, datasets, annotation, evaluation, system, teams, files, super_admin, labels
from app.config import get_settings
from app.middleware.audit import AuditMiddleware
from app.middleware.rate_limit import limiter, rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _seed_super_admin():
    """Auto-create the Super Admin account if it doesn't exist.
    Runs inside the server process so SQLAlchemy Enum handling is consistent."""
    from app.database import SessionLocal
    from app.models.user import User, UserRole, UserStatus
    from app.utils.security import get_password_hash

    SA_USERNAME = os.environ.get("SA_USERNAME", "superadmin")
    SA_EMAIL = os.environ.get("SA_EMAIL", "admin@example.com")
    SA_PASSWORD = os.environ.get("SA_PASSWORD", "")

    if not SA_PASSWORD:
        logger.warning("SA_PASSWORD not set — skipping Super Admin auto-seed. "
                        "Run seed_super_admin.py manually with SA_PASSWORD env var.")
        return

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        if existing:
            return  # already seeded

        collision = db.query(User).filter(
            (User.username == SA_USERNAME) | (User.email == SA_EMAIL)
        ).first()
        if collision:
            logger.warning(f"Cannot seed Super Admin: username/email taken by user #{collision.id}")
            return

        user = User(
            username=SA_USERNAME,
            email=SA_EMAIL,
            password_hash=get_password_hash(SA_PASSWORD),
            role=UserRole.SUPER_ADMIN,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.commit()
        logger.info(f"Super Admin account created: {SA_USERNAME} (id={user.id})")
    except Exception as e:
        logger.error(f"Failed to seed Super Admin: {e}")
        db.rollback()
    finally:
        db.close()


# In development, auto-create tables for convenience.
# In production, use `alembic upgrade head` before starting the app.
settings = get_settings()
if settings.ENV == "development":
    Base.metadata.create_all(bind=engine)
    ensure_annotation_schema()  # additively patch new annotation columns onto existing tables
    _seed_super_admin()

app = FastAPI(
    title="TagCast API",
    description="AI 数据标注平台后端 API",
    version="1.0.0",
    docs_url="/docs" if settings.ENV == "development" else None,
    redoc_url="/redoc" if settings.ENV == "development" else None,
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled error: {exc}\n{traceback.format_exc()}")
    detail = str(exc) if settings.ENV == "development" else "Internal server error"
    return JSONResponse(
        status_code=500,
        content={"code": 500, "message": detail},
    )

_allowed_methods = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]
_allowed_headers = ["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=_allowed_methods,
    allow_headers=_allowed_headers,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

app.add_middleware(AuditMiddleware)


# In development, prevent the browser from caching frontend assets so that
# code changes are picked up immediately (no need to hard-refresh).
if settings.ENV == "development":
    from starlette.middleware.base import BaseHTTPMiddleware

    class NoCacheStaticMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            response = await call_next(request)
            path = request.url.path
            if path.startswith("/assets") or path.startswith("/pages") or path == "/":
                response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                response.headers["Pragma"] = "no-cache"
                response.headers["Expires"] = "0"
            return response

    app.add_middleware(NoCacheStaticMiddleware)


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(datasets.router)
app.include_router(annotation.router)
app.include_router(evaluation.router)
app.include_router(system.router)
app.include_router(teams.router)
app.include_router(files.router)
app.include_router(super_admin.router)
app.include_router(labels.router)


upload_dir = os.path.abspath(settings.UPLOAD_DIR)
os.makedirs(upload_dir, exist_ok=True)
# NOTE: Uploads are served via /api/files/{file_id} with auth check.
# Do NOT mount StaticFiles for uploads — it bypasses authentication.

# ── In development, serve the frontend from the backend for convenience ──
# This avoids the need for Nginx locally. In production, Nginx handles this.
_project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_assets_dir = os.path.join(_project_root, "assets")
_pages_dir = os.path.join(_project_root, "pages")
_index_file = os.path.join(_project_root, "index.html")

if os.path.isdir(_assets_dir):
    app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")

if os.path.isdir(_pages_dir):
    app.mount("/pages", StaticFiles(directory=_pages_dir, html=True), name="pages")


@app.get("/")
def root():
    if os.path.isfile(_index_file):
        from fastapi.responses import FileResponse
        return FileResponse(_index_file)
    return {
        "message": "Welcome to TagCast API",
        "version": "1.0.0",
        "docs": "/docs"
    }
