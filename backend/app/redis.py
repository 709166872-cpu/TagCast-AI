from redis.asyncio import Redis

from app.config import get_settings

redis_client: Redis = None


def _get_client() -> Redis:
    global redis_client
    if redis_client is None:
        redis_client = Redis.from_url(
            get_settings().REDIS_URL, decode_responses=True
        )
    return redis_client


async def get_redis() -> Redis:
    return _get_client()
