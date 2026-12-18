import logging
from functools import lru_cache

from redis.asyncio import Redis

from src.core.config import (
    REDIS_CONNECT_TIMEOUT,
    REDIS_DB,
    REDIS_HOST,
    REDIS_PASSWORD,
    REDIS_PORT,
    REDIS_SOCKET_TIMEOUT,
)

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_client() -> Redis:
    return Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        db=REDIS_DB,
        password=REDIS_PASSWORD or None,
        socket_timeout=REDIS_SOCKET_TIMEOUT,
        socket_connect_timeout=REDIS_CONNECT_TIMEOUT,
        decode_responses=True,
    )


async def ping() -> bool:
    try:
        return bool(await get_client().ping())
    except Exception:
        log.warning("redis unreachable at %s:%s", REDIS_HOST, REDIS_PORT, exc_info=True)
        return False


async def close() -> None:
    client = get_client()
    get_client.cache_clear()
    try:
        await client.aclose()
    except Exception:
        log.warning("redis close failed", exc_info=True)
