import pytest
from fakeredis import FakeAsyncRedis

from src.core import limits
from src.core.limits import Rule, consume, reset, rule_for


class Unreachable:
    def pipeline(self):
        raise ConnectionError("redis is down")

    async def zrange(self, *args, **kwargs):
        raise ConnectionError("redis is down")

    async def zrem(self, *args, **kwargs):
        raise ConnectionError("redis is down")

    async def delete(self, *args, **kwargs):
        raise ConnectionError("redis is down")


@pytest.fixture
def window(monkeypatch):
    monkeypatch.setattr(limits, "LIMITS_ENABLED", True)
    monkeypatch.setitem(limits.RULES, "probe", Rule(allow=3, per_seconds=60))
    client = FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(limits, "get_client", lambda: client)
    return client


@pytest.fixture
def broken(monkeypatch):
    monkeypatch.setattr(limits, "LIMITS_ENABLED", True)
    monkeypatch.setitem(limits.RULES, "probe", Rule(allow=1, per_seconds=60))
    monkeypatch.setattr(limits, "get_client", Unreachable)


async def test_calls_under_the_limit_pass(window):
    for _ in range(3):
        assert (await consume("probe", "ada")).allowed


async def test_the_call_over_the_limit_is_refused(window):
    for _ in range(3):
        await consume("probe", "ada")

    assert not (await consume("probe", "ada")).allowed


async def test_a_refusal_says_how_long_to_wait(window):
    for _ in range(4):
        verdict = await consume("probe", "ada")

    assert 0 < verdict.retry_after <= 60


async def test_a_refused_call_does_not_hold_a_slot(window):
    for _ in range(3):
        await consume("probe", "ada")

    await consume("probe", "ada")
    await consume("probe", "ada")

    assert await window.zcard("rl:probe:ada") == 3


async def test_each_caller_gets_their_own_window(window):
    for _ in range(4):
        await consume("probe", "ada")

    assert (await consume("probe", "grace")).allowed


async def test_buckets_do_not_share_a_window(window, monkeypatch):
    monkeypatch.setitem(limits.RULES, "other", Rule(allow=3, per_seconds=60))
    for _ in range(4):
        await consume("probe", "ada")

    assert (await consume("other", "ada")).allowed


async def test_entries_older_than_the_window_stop_counting(window):
    for _ in range(3):
        await consume("probe", "ada")
    await window.zremrangebyscore("rl:probe:ada", "-inf", "+inf")

    assert (await consume("probe", "ada")).allowed


async def test_the_window_expires_on_its_own(window):
    await consume("probe", "ada")

    assert 0 < await window.ttl("rl:probe:ada") <= 60


async def test_reset_clears_a_window(window):
    for _ in range(4):
        await consume("probe", "ada")
    await reset("probe", "ada")

    assert (await consume("probe", "ada")).allowed


async def test_limits_off_lets_everything_through(monkeypatch, window):
    monkeypatch.setattr(limits, "LIMITS_ENABLED", False)

    for _ in range(50):
        assert (await consume("probe", "ada")).allowed


async def test_an_unreachable_redis_lets_calls_through(broken):
    for _ in range(5):
        assert (await consume("probe", "ada")).allowed


async def test_reset_never_raises_when_redis_is_down(broken):
    await reset("probe", "ada")


async def test_an_unknown_bucket_is_a_configuration_error():
    with pytest.raises(KeyError):
        rule_for("no-such-limit")


def test_every_limit_the_routes_ask_for_is_configured():
    for bucket in ("login", "register", "refresh", "chat", "upload", "general"):
        assert rule_for(bucket).allow > 0
