from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from src.api.dependencies import get_current_user
from src.api.main import app
from src.api.routes import documents as route
from src.db import storage

API = "http://test/api/v1"


@pytest.fixture
async def client(stub_db):
    stub_db.rows["d1"] = SimpleNamespace(id="d1", user_id="u1")
    stub_db.rows["d2"] = SimpleNamespace(id="d2", user_id="u2")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def stub_storage(monkeypatch):
    def install(result):
        captured = {}

        async def get_bytes(uri):
            captured["uri"] = uri
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(route.storage, "get_bytes", get_bytes)
        return captured

    return install


def test_the_key_is_rebuilt_under_the_owners_prefix():
    key = route.asset_key("u1", "d1", "images/picture-0.png")

    assert key == "u1/d1/images/picture-0.png"


@pytest.mark.parametrize(
    "key",
    [
        "../../other/raw.pdf",
        "images/../../../etc/passwd",
        "..",
        "./.",
        "images\\..\\..\\raw.pdf",
        "",
        "/",
    ],
)
def test_traversal_and_empty_keys_are_rejected(key):
    with pytest.raises(HTTPException) as caught:
        route.asset_key("u1", "d1", key)

    assert caught.value.status_code == 400


def test_a_leading_slash_does_not_escape_the_prefix():
    assert route.asset_key("u1", "d1", "/images/x.png") == "u1/d1/images/x.png"


async def test_an_asset_is_proxied_as_bytes(client, stub_storage):
    captured = stub_storage(b"\x89PNG\r\n")

    response = await client.get(f"{API}/documents/d1/assets/images/picture-0.png")

    assert response.status_code == 200
    assert response.content == b"\x89PNG\r\n"
    assert response.headers["content-type"] == "image/png"
    assert captured["uri"] == storage.to_uri("u1/d1/images/picture-0.png")


async def test_a_missing_object_is_a_404(client, stub_storage):
    stub_storage(storage.ObjectNotFound("gone"))

    response = await client.get(f"{API}/documents/d1/assets/images/picture-0.png")

    assert response.status_code == 404


async def test_another_users_document_is_a_404(client, stub_storage):
    stub_storage(b"secret")

    response = await client.get(f"{API}/documents/d2/assets/images/picture-0.png")

    assert response.status_code == 404


async def test_an_unknown_document_is_a_404(client, stub_storage):
    stub_storage(b"secret")

    assert (
        await client.get(f"{API}/documents/nope/assets/images/picture-0.png")
    ).status_code == 404


def test_events_is_not_swallowed_by_the_document_route():
    paths = [r.path for r in route.router.routes]

    assert paths.index("/documents/events") < paths.index("/documents/{document_id}")
