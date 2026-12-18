import logging
import os
import secrets
from contextlib import contextmanager
from typing import Any, Iterator

from langfuse import Langfuse, propagate_attributes

from src.core.config import (
    API_VERSION,
    LANGFUSE_BASE_URL,
    LANGFUSE_PUBLIC_KEY,
    LANGFUSE_SECRET_KEY,
    TRACING_ENABLED,
    TRACING_ENVIRONMENT,
    TRACING_FLUSH_INTERVAL,
)

log = logging.getLogger(__name__)

ENABLED = bool(TRACING_ENABLED and LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY)

_client: Langfuse | None = None


class _Null:
    def update(self, **fields: Any) -> None: ...

    def end(self) -> None: ...


NULL = _Null()


def setup_tracing(service: str) -> None:
    global _client
    if not ENABLED or _client is not None:
        return
    os.environ.setdefault("OTEL_SERVICE_NAME", service)
    try:
        _client = Langfuse(
            public_key=LANGFUSE_PUBLIC_KEY,
            secret_key=LANGFUSE_SECRET_KEY,
            base_url=LANGFUSE_BASE_URL,
            environment=TRACING_ENVIRONMENT,
            release=API_VERSION,
            flush_interval=TRACING_FLUSH_INTERVAL,
        )
    except Exception:
        log.warning("tracing off: could not start the langfuse client", exc_info=True)
        _client = None
    else:
        log.info(
            "tracing %s %s to %s as %s",
            service,
            API_VERSION,
            LANGFUSE_BASE_URL,
            TRACING_ENVIRONMENT,
        )


def shutdown_tracing() -> None:
    global _client
    if _client is None:
        return
    try:
        _client.shutdown()
    except Exception:
        log.warning("langfuse shutdown failed", exc_info=True)
    finally:
        _client = None


def new_trace_id() -> str:
    return secrets.token_hex(16)


def _set(fields: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in fields.items() if value is not None}


def record(handle: Any, **fields: Any) -> None:
    try:
        handle.update(**fields)
    except Exception:
        log.warning("could not record trace fields", exc_info=True)


def end(handle: Any) -> None:
    try:
        handle.end()
    except Exception:
        log.warning("could not end span", exc_info=True)


@contextmanager
def span(name: str, as_type: str = "span", **fields: Any) -> Iterator[Any]:
    if _client is None:
        yield NULL
        return
    try:
        opened = _client.start_as_current_observation(
            as_type=as_type, name=name, **_set(fields)
        )
    except Exception:
        log.warning("could not open span %s", name, exc_info=True)
        yield NULL
        return
    with opened as handle:
        yield handle


def open_span(name: str, as_type: str = "generation", **fields: Any) -> Any:
    if _client is None:
        return NULL
    try:
        return _client.start_observation(as_type=as_type, name=name, **_set(fields))
    except Exception:
        log.warning("could not open span %s", name, exc_info=True)
        return NULL


@contextmanager
def attributes(**fields: Any) -> Iterator[None]:
    if _client is None:
        yield
        return
    try:
        opened = propagate_attributes(**fields)
    except Exception:
        log.warning("could not set trace attributes", exc_info=True)
        yield
        return
    with opened:
        yield
