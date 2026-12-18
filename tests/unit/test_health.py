import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.main import app
from src.core import health
from src.core.health import DEGRADED, DOWN, READY, UNAVAILABLE, UP, Check, inspect, verdict

BASE = "http://test"


def probes(**outcomes):
    def make(outcome):
        async def probe() -> None:
            if isinstance(outcome, BaseException):
                raise outcome
            if outcome == "hang":
                await asyncio.sleep(10)

        return probe

    return {name: make(outcome) for name, outcome in outcomes.items()}


@pytest.fixture
def stub(monkeypatch):
    def apply(required=("postgres",), timeout=0.2, **outcomes):
        monkeypatch.setattr(health, "PROBES", probes(**outcomes))
        monkeypatch.setattr(health, "HEALTH_REQUIRED", frozenset(required))
        monkeypatch.setattr(health, "HEALTH_TIMEOUT", timeout)

    return apply


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE) as session:
        yield session


async def test_everything_up_is_ready(stub):
    stub(postgres=None, redis=None)

    report = await inspect()

    assert report.status == READY
    assert all(check.status == UP for check in report.checks)
    assert report.healthy


async def test_an_optional_service_down_is_degraded(stub):
    stub(postgres=None, redis=ConnectionError("refused"))

    report = await inspect()

    assert report.status == DEGRADED
    assert report.healthy


async def test_a_required_service_down_is_unavailable(stub):
    stub(postgres=ConnectionError("refused"), redis=None)

    report = await inspect()

    assert report.status == UNAVAILABLE
    assert not report.healthy


async def test_a_failing_check_reports_why(stub):
    stub(postgres=None, redis=ConnectionError("connection refused"))

    report = await inspect()
    redis = next(check for check in report.checks if check.name == "redis")

    assert redis.status == DOWN
    assert "connection refused" in redis.error


async def test_a_hanging_check_is_cut_off(stub):
    stub(postgres=None, redis="hang")

    report = await inspect()
    redis = next(check for check in report.checks if check.name == "redis")

    assert redis.status == DOWN
    assert "timed out" in redis.error


async def test_one_hanging_check_does_not_stall_the_others(stub):
    stub(postgres=None, redis="hang", qdrant="hang", storage="hang", timeout=0.2)

    started = asyncio.get_running_loop().time()
    await inspect()
    elapsed = asyncio.get_running_loop().time() - started

    assert elapsed < 0.6


async def test_a_reason_is_kept_short(stub):
    stub(postgres=None, redis=RuntimeError("x" * 500))

    report = await inspect()
    redis = next(check for check in report.checks if check.name == "redis")

    assert len(redis.error) <= 200


async def test_only_the_first_line_of_a_reason_is_kept(stub):
    stub(postgres=None, redis=RuntimeError("refused\nstack frame\nanother"))

    report = await inspect()
    redis = next(check for check in report.checks if check.name == "redis")

    assert redis.error == "refused"


def test_a_passing_check_carries_no_error():
    assert "error" not in Check("redis", UP, 3).as_dict()


def test_verdict_ignores_failures_that_are_not_required(monkeypatch):
    monkeypatch.setattr(health, "HEALTH_REQUIRED", frozenset({"postgres"}))

    assert verdict([Check("llm", DOWN, 1, "nope"), Check("postgres", UP, 1)]) == DEGRADED


def test_every_configured_requirement_is_actually_probed():
    assert health.HEALTH_REQUIRED <= set(health.PROBES)


async def test_liveness_never_touches_a_dependency(stub, client):
    stub(postgres=ConnectionError("refused"))

    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_readiness_answers_200_while_degraded(stub, client):
    stub(postgres=None, redis=ConnectionError("refused"))

    response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json()["status"] == DEGRADED
    assert response.json()["checks"]["redis"]["status"] == DOWN


async def test_readiness_answers_503_when_the_database_is_gone(stub, client):
    stub(postgres=ConnectionError("refused"))

    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == UNAVAILABLE


async def test_readiness_reports_a_version_and_latencies(stub, client):
    stub(postgres=None, redis=None)

    body = (await client.get("/health/ready")).json()

    assert body["version"]
    assert all(check["latency_ms"] >= 0 for check in body["checks"].values())


async def test_readiness_is_not_rate_limited(stub, client, monkeypatch):
    stub(postgres=None)
    monkeypatch.setattr("src.core.limits.LIMITS_ENABLED", True)

    for _ in range(80):
        assert (await client.get("/health/ready")).status_code == 200
