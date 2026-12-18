import logging
import secrets
import time
from dataclasses import dataclass
from math import ceil

from src.core.config import LIMIT_RULES, LIMITS_ENABLED
from src.db.redis import get_client

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rule:
    allow: int
    per_seconds: int


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    retry_after: int


RULES = {name: Rule(*values) for name, values in LIMIT_RULES.items()}

ALLOWED = Verdict(True, 0)


def rule_for(bucket: str) -> Rule:
    try:
        return RULES[bucket]
    except KeyError:
        raise KeyError(f"no rate limit named {bucket} in config") from None


def _key(bucket: str, identity: str) -> str:
    return f"rl:{bucket}:{identity}"


async def _wait_for(key: str, rule: Rule, now: float) -> int:
    oldest = await get_client().zrange(key, 0, 0, withscores=True)
    if not oldest:
        return rule.per_seconds
    return max(1, ceil(rule.per_seconds - (now - oldest[0][1])))


async def consume(bucket: str, identity: str) -> Verdict:
    if not LIMITS_ENABLED:
        return ALLOWED

    rule = rule_for(bucket)
    key = _key(bucket, identity)
    now = time.time()
    member = f"{now:.6f}:{secrets.token_hex(4)}"

    try:
        pipe = get_client().pipeline()
        pipe.zremrangebyscore(key, "-inf", now - rule.per_seconds)
        pipe.zadd(key, {member: now})
        pipe.zcard(key)
        pipe.expire(key, rule.per_seconds)
        _, _, used, _ = await pipe.execute()
    except Exception:
        log.warning("could not apply the %s rate limit, allowing", bucket, exc_info=True)
        return ALLOWED

    if used <= rule.allow:
        return ALLOWED

    try:
        await get_client().zrem(key, member)
        return Verdict(False, await _wait_for(key, rule, now))
    except Exception:
        log.warning("could not measure the %s window", bucket, exc_info=True)
        return Verdict(False, rule.per_seconds)


async def reset(bucket: str, identity: str) -> None:
    try:
        await get_client().delete(_key(bucket, identity))
    except Exception:
        log.warning("could not clear the %s window", bucket, exc_info=True)
