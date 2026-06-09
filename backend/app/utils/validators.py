from fastapi import Query
from typing import Optional
from app.config import get_settings

settings = get_settings()


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def validated_search(
    search: Optional[str] = Query(None, max_length=settings.MAX_SEARCH_LENGTH)
) -> Optional[str]:
    if search is not None:
        search = search.strip()
        if not search:
            return None
        search = escape_like(search)
    return search
