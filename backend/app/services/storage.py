import uuid
from pathlib import Path

import aiofiles

from app.config import get_settings


class LocalStorageService:
    def __init__(self):
        self.base_path = get_settings().upload_path

    def _dataset_path(self, dataset_id: int, sub: str = "raw") -> Path:
        path = self.base_path / "datasets" / str(dataset_id) / sub
        path.mkdir(parents=True, exist_ok=True)
        return path

    async def save_file(self, dataset_id: int, filename: str, content: bytes) -> str:
        ext = Path(filename).suffix
        stored_name = f"{uuid.uuid4().hex}{ext}"
        dest = self._dataset_path(dataset_id) / stored_name

        async with aiofiles.open(dest, "wb") as f:
            await f.write(content)

        return str(dest.relative_to(self.base_path))

    async def delete_file(self, relative_path: str) -> None:
        full_path = self.base_path / relative_path
        if full_path.exists():
            full_path.unlink()

    async def read_file(self, relative_path: str) -> bytes:
        full_path = self.base_path / relative_path
        async with aiofiles.open(full_path, "rb") as f:
            return await f.read()

    def get_full_path(self, relative_path: str) -> Path:
        return self.base_path / relative_path


storage_service = LocalStorageService()
