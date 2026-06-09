from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.config import get_settings

settings = get_settings()

_is_sqlite = settings.DATABASE_URL.startswith("sqlite")

if _is_sqlite:
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
else:
    engine = create_engine(
        settings.DATABASE_URL,
        pool_size=10,
        max_overflow=20,
        pool_timeout=30,
        pool_pre_ping=True,
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Columns added by the annotation module rebuild (产品修改方案). Each entry is
# (table, column, "TYPE [DEFAULT ...]"). Applied additively via ALTER TABLE so
# existing dev databases pick up the new fields without a destructive rebuild.
_REBUILD_COLUMNS = [
    ("annotation_projects", "modality", "VARCHAR(20)"),
    ("annotation_projects", "annotation_method", "VARCHAR(20)"),
    ("annotation_projects", "config", "JSON"),
    ("annotation_projects", "ai_assist", "BOOLEAN DEFAULT 0"),
    ("annotation_projects", "source_project_id", "INTEGER"),
    ("annotation_tasks", "draft", "JSON"),
]


def ensure_annotation_schema():
    """Idempotently add the new annotation columns to pre-existing tables.

    `Base.metadata.create_all` creates *missing tables* (e.g. label_sets) but
    never alters existing ones, so columns added to AnnotationProject/Task must
    be patched in here. Safe to run on every startup."""
    from sqlalchemy import inspect, text
    import logging
    log = logging.getLogger(__name__)

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table, column, coltype in _REBUILD_COLUMNS:
            if table not in existing_tables:
                continue  # table will be created fresh by create_all with full schema
            cols = {c["name"] for c in inspector.get_columns(table)}
            if column in cols:
                continue
            try:
                conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {coltype}'))
                log.info(f"[migration] added {table}.{column}")
            except Exception as e:  # pragma: no cover - defensive
                log.warning(f"[migration] could not add {table}.{column}: {e}")
