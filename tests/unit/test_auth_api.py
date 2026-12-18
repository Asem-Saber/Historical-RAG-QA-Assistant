from types import SimpleNamespace

import pytest
from fakeredis import FakeAsyncRedis
from httpx import ASGITransport, AsyncClient

from src.api.dependencies import get_current_user
from src.api.main import app
from src.core import limits, tokens
from src.core.config import REFRESH_COOKIE_NAME
from src.core.limits import Rule
from src.core.security import decode_access_token

API = "http://test/api/v1"
SECRET = "auth-route-secret-" + "x" * 32


class Unreachable:
    def pipeline(self):
        raise ConnectionError("redis is down")

    async def get(self, *args, **kwargs):
        raise ConnectionError("redis is down")

    async def set(self, *args, **kwargs):
        raise ConnectionError("redis is down")


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr("src.core.security.JWT_SECRET", SECRET)
    client = FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(tokens, "get_client", lambda: client)
    return client


@pytest.fixture
def broken(monkeypatch):
    monkeypatch.setattr("src.core.security.JWT_SECRET", SECRET)
    monkeypatch.setattr(tokens, "get_client", Unreachable)


@pytest.fixture
def signed_in():
    user = SimpleNamespace(id="u1", email="ada@example.com", username="Ada")
    app.dependency_overrides[get_current_user] = lambda: user
    yield user
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=API) as session:
        yield session


async def start(client, user_id="u1"):
    held = await tokens.issue(user_id)
    client.cookies.set(REFRESH_COOKIE_NAME, held.token)
    return held


async def test_refresh_without_a_cookie_is_rejected(store, client):
    response = await client.post("/auth/refresh")

    assert response.status_code == 401


async def test_refresh_with_an_unknown_cookie_is_rejected(store, client):
    client.cookies.set(REFRESH_COOKIE_NAME, "never-issued")
    response = await client.post("/auth/refresh")

    assert response.status_code == 401


async def test_refresh_returns_an_access_token_for_the_right_user(store, client):
    held = await start(client)
    response = await client.post("/auth/refresh")

    assert response.status_code == 200
    claims = decode_access_token(response.json()["access_token"])
    assert claims.user_id == "u1"
    assert claims.family == held.family


async def test_refresh_rotates_the_cookie(store, client):
    held = await start(client)
    response = await client.post("/auth/refresh")

    issued = response.cookies[REFRESH_COOKIE_NAME]
    assert issued != held.token


async def test_the_cookie_is_http_only_and_scoped_to_auth(store, client):
    await start(client)
    response = await client.post("/auth/refresh")

    header = response.headers["set-cookie"]
    assert "HttpOnly" in header
    assert "Path=/api/v1/auth" in header
    assert "SameSite=lax" in header


async def test_a_spent_cookie_cannot_be_replayed(store, client):
    held = await start(client)
    await client.post("/auth/refresh")

    client.cookies.set(REFRESH_COOKIE_NAME, held.token)
    response = await client.post("/auth/refresh")

    assert response.status_code == 401


async def test_replaying_a_cookie_kills_the_live_session_too(store, client):
    held = await start(client)
    rotated = (await client.post("/auth/refresh")).cookies[REFRESH_COOKIE_NAME]

    client.cookies.set(REFRESH_COOKIE_NAME, held.token)
    await client.post("/auth/refresh")

    client.cookies.set(REFRESH_COOKIE_NAME, rotated)
    response = await client.post("/auth/refresh")

    assert response.status_code == 401


async def test_logout_ends_the_session(store, client):
    await start(client)
    response = await client.post("/auth/logout")

    assert response.status_code == 204
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_logout_revokes_the_access_token_as_well(store, client):
    held = await start(client)
    await client.post("/auth/logout")

    assert await tokens.is_revoked("u1", held.family, tokens._now())


async def test_logout_without_a_cookie_is_still_fine(store, client):
    response = await client.post("/auth/logout")

    assert response.status_code == 204


async def test_logout_all_revokes_every_family(store, client, signed_in):
    first = await tokens.issue("u1")
    second = await tokens.issue("u1")
    at = tokens._now()

    response = await client.post("/auth/logout-all")

    assert response.status_code == 204
    assert await tokens.is_revoked("u1", first.family, at)
    assert await tokens.is_revoked("u1", second.family, at)


async def test_too_many_logins_from_one_address_are_refused(store, client, monkeypatch):
    monkeypatch.setattr("src.core.limits.LIMITS_ENABLED", True)
    monkeypatch.setattr("src.core.limits.get_client", lambda: store)
    monkeypatch.setitem(limits.RULES, "login", Rule(allow=2, per_seconds=60))
    body = {"email": "ada@example.com", "password": "wrong-but-well-formed"}

    seen = [(await client.post("/auth/login", json=body)).status_code for _ in range(3)]

    assert seen[-1] == 429


async def test_a_refusal_tells_the_caller_when_to_come_back(store, client, monkeypatch):
    monkeypatch.setattr("src.core.limits.LIMITS_ENABLED", True)
    monkeypatch.setattr("src.core.limits.get_client", lambda: store)
    monkeypatch.setitem(limits.RULES, "login", Rule(allow=1, per_seconds=60))
    body = {"email": "ada@example.com", "password": "wrong-but-well-formed"}

    await client.post("/auth/login", json=body)
    refused = await client.post("/auth/login", json=body)

    assert refused.status_code == 429
    assert 0 < int(refused.headers["Retry-After"]) <= 60


async def test_a_spoofed_forwarding_header_is_ignored_by_default(store, client, monkeypatch):
    monkeypatch.setattr("src.core.limits.LIMITS_ENABLED", True)
    monkeypatch.setattr("src.core.limits.get_client", lambda: store)
    monkeypatch.setattr("src.api.dependencies.TRUSTED_PROXY", False)
    monkeypatch.setitem(limits.RULES, "login", Rule(allow=1, per_seconds=60))
    body = {"email": "ada@example.com", "password": "wrong-but-well-formed"}

    await client.post("/auth/login", json=body)
    refused = await client.post("/auth/login", json=body, headers={"X-Real-IP": "9.9.9.9"})

    assert refused.status_code == 429


async def test_a_trusted_proxy_separates_callers(store, client, monkeypatch):
    monkeypatch.setattr("src.core.limits.LIMITS_ENABLED", True)
    monkeypatch.setattr("src.core.limits.get_client", lambda: store)
    monkeypatch.setattr("src.api.dependencies.TRUSTED_PROXY", True)
    monkeypatch.setitem(limits.RULES, "login", Rule(allow=1, per_seconds=60))
    body = {"email": "ada@example.com", "password": "wrong-but-well-formed"}

    await client.post("/auth/login", json=body, headers={"X-Real-IP": "1.1.1.1"})
    other = await client.post("/auth/login", json=body, headers={"X-Real-IP": "2.2.2.2"})

    assert other.status_code != 429


async def test_refresh_fails_loudly_when_redis_is_down(broken, client):
    client.cookies.set(REFRESH_COOKIE_NAME, "anything")
    response = await client.post("/auth/refresh")

    assert response.status_code == 503
