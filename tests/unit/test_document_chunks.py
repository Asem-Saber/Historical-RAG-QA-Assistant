from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.dependencies import get_current_user
from src.api.main import app
from src.api.routes import documents as route
from src.db import storage

API = "http://test/api/v1"


def a_chunk(index: int, **overrides):
    return {
        "index": index,
        "kind": "text",
        "text": f"chunk {index}",
        "heading_path": ["Abstract"],
        "pages": [index + 1],
        "n_tokens": 40 + index,
        **overrides,
    }


@pytest.fixture
async def client(stub_db):
    stub_db.rows["d1"] = SimpleNamespace(id="d1", user_id="u1")
    stub_db.rows["d2"] = SimpleNamespace(id="d2", user_id="someone-else")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def stored(monkeypatch):
    def install(result):
        captured = {}

        async def get_json(uri):
            captured["uri"] = uri
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(route.storage, "get_json", get_json)
        return captured

    return install


async def test_the_stored_chunks_come_back_in_order(client, stored):
    captured = stored([a_chunk(0), a_chunk(1)])

    response = await client.get(f"{API}/documents/d1/chunks")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [chunk["index"] for chunk in body["chunks"]] == [0, 1]
    assert body["chunks"][0]["text"] == "chunk 0"
    assert body["chunks"][0]["heading_path"] == ["Abstract"]
    assert captured["uri"] == storage.to_uri("u1/d1/chunks.json")


async def test_the_window_is_a_slice_of_the_whole(client, stored):
    stored([a_chunk(index) for index in range(10)])

    body = (await client.get(f"{API}/documents/d1/chunks?limit=3&offset=4")).json()

    assert body["total"] == 10
    assert [chunk["index"] for chunk in body["chunks"]] == [4, 5, 6]


async def test_a_document_with_nothing_stored_reports_none(client, stored):
    stored(storage.ObjectNotFound("no chunks yet"))

    response = await client.get(f"{API}/documents/d1/chunks")

    assert response.status_code == 200
    assert response.json() == {"total": 0, "chunks": []}


async def test_a_chunk_missing_its_extras_still_renders(client, stored):
    stored([{"text": "bare"}])

    chunk = (await client.get(f"{API}/documents/d1/chunks")).json()["chunks"][0]

    assert chunk == {
        "index": 0,
        "kind": "text",
        "text": "bare",
        "heading_path": [],
        "pages": [],
        "n_tokens": 0,
    }


async def test_another_users_chunks_are_a_404(client, stored):
    stored([a_chunk(0)])

    assert (await client.get(f"{API}/documents/d2/chunks")).status_code == 404


async def test_an_unknown_document_is_a_404(client, stored):
    stored([a_chunk(0)])

    assert (await client.get(f"{API}/documents/nope/chunks")).status_code == 404


async def test_the_chunks_route_is_not_swallowed_by_the_document_route():
    paths = [r.path for r in route.router.routes]

    assert paths.index("/documents/{document_id}/chunks") < paths.index(
        "/documents/{document_id}"
    )
