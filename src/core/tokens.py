import hashlib
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime

from src.core.config import REFRESH_TOKEN_DAYS
from src.core.security import AuthError, new_family
from src.db.redis import get_client

log = logging.getLogger(__name__)

TTL = REFRESH_TOKEN_DAYS * 24 * 60 * 60


class RefreshRejected(AuthError):
    pass


class StoreUnavailable(AuthError):
    pass


@dataclass(frozen=True)
class Grant:
    token: str
    user_id: str
    family: str


def _now() -> int:
    return int(datetime.now(UTC).timestamp())


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _record(digest: str) -> str:
    return f"rf:{digest}"


def _spent(digest: str) -> str:
    return f"rf:spent:{digest}"


def _held(family: str) -> str:
    return f"rf:fam:{family}"


def _dead_family(family: str) -> str:
    return f"rv:fam:{family}"


def _dead_user(user_id: str) -> str:
    return f"rv:user:{user_id}"


async def issue(user_id: str, family: str | None = None) -> Grant:
    family = family or new_family()
    token = secrets.token_urlsafe(32)
    digest = _digest(token)
    body = json.dumps({"user_id": user_id, "family": family, "iat": _now()})

    try:
        pipe = get_client().pipeline()
        pipe.set(_record(digest), body, ex=TTL)
        pipe.set(_held(family), digest, ex=TTL)
        await pipe.execute()
    except Exception as exc:
        log.warning("could not store a refresh token", exc_info=True)
        raise StoreUnavailable("refresh store is unreachable") from exc

    return Grant(token, user_id, family)


async def rotate(token: str) -> Grant:
    digest = _digest(token)
    client = get_client()

    try:
        pipe = client.pipeline()
        pipe.get(_record(digest))
        pipe.get(_spent(digest))
        body, spent = await pipe.execute()
    except Exception as exc:
        log.warning("could not read a refresh token", exc_info=True)
        raise StoreUnavailable("refresh store is unreachable") from exc

    if body is None:
        if spent is not None:
            log.warning("refresh token replayed, revoking family %s", spent)
            await revoke_family(str(spent))
        raise RefreshRejected("refresh token is not valid")

    record = json.loads(body)
    user_id = str(record["user_id"])
    family = str(record["family"])

    if await is_revoked(user_id, family, int(record["iat"]), fail_open=False):
        raise RefreshRejected("refresh token is not valid")

    try:
        pipe = client.pipeline()
        pipe.delete(_record(digest))
        pipe.set(_spent(digest), family, ex=TTL)
        await pipe.execute()
    except Exception as exc:
        log.warning("could not spend a refresh token", exc_info=True)
        raise StoreUnavailable("refresh store is unreachable") from exc

    return await issue(user_id, family)


async def is_revoked(
    user_id: str, family: str, issued_at: int, fail_open: bool = True
) -> bool:
    try:
        pipe = get_client().pipeline()
        pipe.get(_dead_family(family))
        pipe.get(_dead_user(user_id))
        dead, cutoff = await pipe.execute()
    except Exception as exc:
        log.warning("could not check token revocation", exc_info=True)
        if fail_open:
            return False
        raise StoreUnavailable("revocation store is unreachable") from exc

    if dead is not None:
        return True
    return cutoff is not None and issued_at < int(cutoff)


async def revoke_family(family: str) -> None:
    try:
        client = get_client()
        digest = await client.get(_held(family))
        pipe = client.pipeline()
        pipe.set(_dead_family(family), "1", ex=TTL)
        pipe.delete(_held(family))
        if digest is not None:
            pipe.delete(_record(str(digest)))
        await pipe.execute()
    except Exception:
        log.warning("could not revoke family %s", family, exc_info=True)


async def retire(token: str) -> None:
    digest = _digest(token)
    try:
        pipe = get_client().pipeline()
        pipe.get(_record(digest))
        pipe.get(_spent(digest))
        body, spent = await pipe.execute()
    except Exception:
        log.warning("could not read the refresh token being retired", exc_info=True)
        return

    family = json.loads(body)["family"] if body is not None else spent
    if family is not None:
        await revoke_family(str(family))


async def revoke_user(user_id: str) -> None:
    try:
        await get_client().set(_dead_user(user_id), _now() + 1, ex=TTL)
    except Exception:
        log.warning("could not revoke every session for %s", user_id, exc_info=True)
