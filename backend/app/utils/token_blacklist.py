"""Token blacklist with Redis, falling back to in-memory store in development."""

import logging
import time
import redis
from app.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

_redis: redis.Redis = None
_redis_available: bool = None  # None = not tested yet


class RedisUnavailableError(Exception):
    """Raised when Redis is unreachable and a fail-safe decision is needed."""
    pass


# ── In-memory fallback (development only) ──
_mem_blacklist: dict = {}   # jti -> expire_timestamp
_mem_refresh_used: dict = {}


def _mem_cleanup():
    """Lazy cleanup of expired entries."""
    now = time.time()
    for store in (_mem_blacklist, _mem_refresh_used):
        expired = [k for k, v in store.items() if v < now]
        for k in expired:
            del store[k]


def _get_redis() -> redis.Redis:
    global _redis, _redis_available
    if _redis is None:
        _redis = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_connect_timeout=2)
    # Test connection once
    if _redis_available is None:
        try:
            _redis.ping()
            _redis_available = True
            logger.info("Redis connected — using Redis for token blacklist")
        except Exception:
            _redis_available = False
            if settings.ENV == "development":
                logger.warning(
                    "Redis not available — using in-memory token store (development only). "
                    "Token blacklist will be lost on restart."
                )
            else:
                logger.error("Redis not available in production!")
    return _redis


def _use_memory() -> bool:
    """Return True if we should use the in-memory fallback."""
    _get_redis()  # triggers connection test
    return not _redis_available and settings.ENV == "development"


# ── Public API ──

def blacklist_token(jti: str, ttl_seconds: int):
    if _use_memory():
        _mem_blacklist[jti] = time.time() + ttl_seconds
        return
    try:
        _get_redis().setex(f"token_blacklist:{jti}", ttl_seconds, "1")
    except (redis.ConnectionError, redis.TimeoutError) as e:
        logger.error(f"Failed to blacklist token {jti}: {e}")
        raise RedisUnavailableError("Failed to blacklist token — Redis unavailable")


def is_token_blacklisted(jti: str) -> bool:
    if _use_memory():
        _mem_cleanup()
        return jti in _mem_blacklist
    try:
        return _get_redis().exists(f"token_blacklist:{jti}") > 0
    except (redis.ConnectionError, redis.TimeoutError) as e:
        logger.error(f"Failed to check token blacklist for {jti}: {e}")
        raise RedisUnavailableError("Cannot verify token status — Redis unavailable")


def mark_refresh_token_used(jti: str, ttl_seconds: int):
    if _use_memory():
        _mem_refresh_used[jti] = time.time() + ttl_seconds
        return
    try:
        _get_redis().setex(f"refresh_used:{jti}", ttl_seconds, "1")
    except (redis.ConnectionError, redis.TimeoutError) as e:
        logger.error(f"Failed to mark refresh token {jti} as used: {e}")
        raise RedisUnavailableError("Failed to mark refresh token — Redis unavailable")


def is_refresh_token_used(jti: str) -> bool:
    if _use_memory():
        _mem_cleanup()
        return jti in _mem_refresh_used
    try:
        return _get_redis().exists(f"refresh_used:{jti}") > 0
    except (redis.ConnectionError, redis.TimeoutError) as e:
        logger.error(f"Failed to check refresh token usage for {jti}: {e}")
        raise RedisUnavailableError("Cannot verify refresh token — Redis unavailable")
