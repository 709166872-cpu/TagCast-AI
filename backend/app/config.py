import logging
import warnings
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings
from functools import lru_cache

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql://postgres:change_me@localhost:5432/tagcast"
    REDIS_URL: str = "redis://localhost:6379/0"
    SECRET_KEY: str = "change-me-to-a-random-secret-key-at-least-32-chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    UPLOAD_DIR: str = "./uploads"
    MAX_FILE_SIZE: int = 524288000  # 500MB
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    ENV: str = "development"
    CORS_ORIGINS: List[str] = ["http://localhost:3000", "http://localhost:8000", "http://127.0.0.1:8000"]

    MAX_SEARCH_LENGTH: int = 100

    RATE_LIMIT_LOGIN: str = "5/minute"
    RATE_LIMIT_REGISTER: str = "3/hour"
    RATE_LIMIT_UPLOAD: str = "30/minute"
    RATE_LIMIT_DEFAULT: str = "60/minute"

    ALLOWED_UPLOAD_EXTENSIONS: List[str] = [
        ".json", ".jsonl", ".csv", ".txt", ".xlsx",
        ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp",
        ".wav", ".mp3", ".flac", ".ogg", ".m4a",
        ".mp4", ".mov", ".avi", ".mkv",
        ".pcd", ".obj", ".ply", ".stl", ".xyz", ".fbx",
    ]

    # Mapping: dataset_type -> allowed file extensions for that type
    TYPE_EXTENSION_MAP: dict = {
        "text": [".json", ".jsonl", ".csv", ".txt", ".xlsx"],
        "image": [".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"],
        "audio": [".wav", ".mp3", ".flac", ".ogg", ".m4a"],
        "video": [".mp4", ".mov", ".avi", ".mkv"],
        "3d": [".pcd", ".obj", ".ply", ".stl", ".xyz", ".fbx"],
    }
    MAX_UPLOAD_FILE_SIZE: int = 104857600  # 100MB per file

    @property
    def upload_path(self) -> Path:
        return Path(self.UPLOAD_DIR).resolve()

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


_WEAK_KEYS = {"tagcast-dev-secret-key-2024", "secret", "changeme", ""}


@lru_cache()
def get_settings() -> Settings:
    s = Settings()
    if s.SECRET_KEY in _WEAK_KEYS or len(s.SECRET_KEY) < 32:
        if s.ENV != "development":
            raise RuntimeError(
                "SECRET_KEY is too weak for non-development environments. "
                "Set a random string of at least 32 characters."
            )
        warnings.warn(
            "SECRET_KEY is weak — acceptable only in development mode.",
            stacklevel=2,
        )
    return s
