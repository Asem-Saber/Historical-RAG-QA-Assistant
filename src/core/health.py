import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

import httpx
from sqlalchemy import text

from src.core.config import (
    HEALTH_REQUIRED,
    HEALTH_TIMEOUT,
    LLM_API_KEY,
    LLM_BASE_URL,
    QDRANT_COLLECTION,
    S3_BUCKET,
)
from src.db import qdrant, storage
from src.db.redis import get_client as redis_client
from src.db.session import get_engine
from src.temporal.client import get_shared_client

log = logging.getLogger(__name__)

UP = "up"
DOWN = "down"

READY = "ready"
DEGRADED = "degraded"
UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    latency_ms: int
    error: str | None = None

    def as_dict(self) -> dict:
        body = {"status": self.status, "latency_ms": self.latency_ms}
        if self.error:
            body["error"] = self.error
        return body


@dataclass(frozen=True)
class Report:
    status: str
    checks: list[Check]

    @property
    def healthy(self) -> bool:
        return self.status != UNAVAILABLE

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "checks": {check.name: check.as_dict() for check in self.checks},
        }


async def _postgres() -> None:
    async with get_engine().connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _qdrant() -> None:
    await qdrant.get_client().collection_exists(QDRANT_COLLECTION)


async def _redis() -> None:
    await redis_client().ping()


async def _storage() -> None:
    await asyncio.to_thread(storage.get_client().head_bucket, Bucket=S3_BUCKET)


async def _temporal() -> None:
    client = await get_shared_client()
    await client.service_client.check_health()


async def _llm() -> None:
    if not LLM_API_KEY:
        raise RuntimeError("LITELLM_MASTER_KEY is not set")
    async with httpx.AsyncClient(timeout=HEALTH_TIMEOUT) as client:
        response = await client.get(
            f"{LLM_BASE_URL.rstrip('/')}/models",
            headers={"Authorization": f"Bearer {LLM_API_KEY}"},
        )
        response.raise_for_status()


PROBES: dict[str, Callable[[], Awaitable[None]]] = {
    "postgres": _postgres,
    "qdrant": _qdrant,
    "redis": _redis,
    "storage": _storage,
    "temporal": _temporal,
    "llm": _llm,
}


def _reason(exc: BaseException) -> str:
    if isinstance(exc, asyncio.TimeoutError):
        return f"timed out after {HEALTH_TIMEOUT:g}s"
    text_of = str(exc).strip().splitlines()
    return (text_of[0] if text_of else type(exc).__name__)[:200]


async def run(name: str, probe: Callable[[], Awaitable[None]]) -> Check:
    started = time.perf_counter()
    try:
        await asyncio.wait_for(probe(), timeout=HEALTH_TIMEOUT)
    except Exception as exc:
        log.warning("health check %s failed", name, exc_info=True)
        return Check(name, DOWN, _elapsed(started), _reason(exc))
    return Check(name, UP, _elapsed(started))


def _elapsed(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def verdict(checks: list[Check]) -> str:
    failed = {check.name for check in checks if check.status != UP}
    if failed & HEALTH_REQUIRED:
        return UNAVAILABLE
    return DEGRADED if failed else READY


async def inspect() -> Report:
    checks = await asyncio.gather(
        *(run(name, probe) for name, probe in PROBES.items())
    )
    return Report(verdict(list(checks)), list(checks))
