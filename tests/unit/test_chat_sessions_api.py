from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.dependencies import get_current_user
from src.api.main import app
from src.api.routes import sessions as route
from src.db.chats import derive_title

API = "http://test/api/v1"
NOW = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def record(
    session_id="s1",
    user_id="u1",
    title="Saved",
    document_ids=None,
    remember=False,
    messages=(),
):
    return SimpleNamespace(
        id=session_id,
        user_id=user_id,
        title=title,
        document_ids=document_ids,
        remember=remember,
        created_at=NOW,
        updated_at=NOW,
        messages=list(messages),
    )


def message(role="user", content="q", sources=None):
    return SimpleNamespace(
        id="m1", role=role, content=content, sources=sources, created_at=NOW
    )


@pytest.fixture
def store(monkeypatch):
    state = SimpleNamespace(sessions={}, removed=[], created=[])

    async def create(db, user_id, title=None, document_ids=None, remember=False):
        new = record(
            session_id=f"s{len(state.sessions) + 1}",
            user_id=user_id,
            title=title or "New Chat",
            document_ids=list(document_ids) if document_ids is not None else None,
            remember=remember,
        )
        state.sessions[new.id] = new
        state.created.append(new)
        return new

    async def get(db, session_id, user_id):
        found = state.sessions.get(session_id)
        return found if found is not None and found.user_id == user_id else None

    async def get_with_messages(db, session_id, user_id):
        return await get(db, session_id, user_id)

    async def list_for_user(db, user_id, limit, offset):
        owned = [s for s in state.sessions.values() if s.user_id == user_id]
        state.page = (limit, offset)
        return owned[offset : offset + limit]

    async def remove(db, session_id):
        state.removed.append(session_id)
        state.sessions.pop(session_id, None)

    for name, fn in (
        ("create", create),
        ("get", get),
        ("get_with_messages", get_with_messages),
        ("list_for_user", list_for_user),
        ("remove", remove),
    ):
        monkeypatch.setattr(route.chats, name, fn)

    state.seed = lambda s: state.sessions.setdefault(s.id, s)
    return state


@pytest.fixture
async def client(stub_db, store):
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
async def anonymous(stub_db):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_sessions_need_authentication(anonymous):
    assert (await anonymous.get(f"{API}/chat/sessions")).status_code == 401


async def test_create_defaults_to_new_chat(client, store):
    response = await client.post(f"{API}/chat/sessions", json={})

    assert response.status_code == 201
    assert response.json()["title"] == "New Chat"
    assert response.json()["document_ids"] is None
    assert store.created[0].user_id == "u1"


async def test_create_accepts_a_title_and_scope(client):
    response = await client.post(
        f"{API}/chat/sessions", json={"title": "Q3", "document_ids": ["doc-a"]}
    )

    assert response.json()["title"] == "Q3"
    assert response.json()["document_ids"] == ["doc-a"]


async def test_list_only_returns_the_callers_sessions(client, store):
    store.seed(record("s1"))
    store.seed(record("s2", user_id="u2"))

    payload = (await client.get(f"{API}/chat/sessions")).json()

    assert [s["id"] for s in payload] == ["s1"]


async def test_list_passes_pagination_through(client, store):
    store.seed(record("s1"))

    await client.get(f"{API}/chat/sessions", params={"limit": 5, "offset": 2})

    assert store.page == (5, 2)


async def test_list_rejects_an_oversized_limit(client):
    assert (
        await client.get(f"{API}/chat/sessions", params={"limit": 1000})
    ).status_code == 422


async def test_get_returns_the_ordered_messages(client, store):
    store.seed(
        record(
            messages=[
                message("user", "why?"),
                message("assistant", "because [1]", sources=[{
                    "number": 1,
                    "chunk_id": "c1",
                    "document_id": "d1",
                    "filename": "d.pdf",
                    "content_type": "text",
                }]),
            ]
        )
    )

    payload = (await client.get(f"{API}/chat/sessions/s1")).json()

    assert [m["role"] for m in payload["messages"]] == ["user", "assistant"]
    assert payload["messages"][0]["sources"] is None
    assert payload["messages"][1]["sources"][0]["filename"] == "d.pdf"


async def test_another_users_session_is_not_found(client, store):
    store.seed(record("s1", user_id="u2"))

    assert (await client.get(f"{API}/chat/sessions/s1")).status_code == 404
    assert (await client.patch(f"{API}/chat/sessions/s1", json={"title": "x"})).status_code == 404
    assert (await client.delete(f"{API}/chat/sessions/s1")).status_code == 404


async def test_patch_renames_without_touching_the_scope(client, store):
    saved = store.seed(record(document_ids=["doc-a"]))

    payload = (await client.patch(f"{API}/chat/sessions/s1", json={"title": "Q3"})).json()

    assert payload["title"] == "Q3"
    assert saved.document_ids == ["doc-a"]


async def test_patch_can_clear_the_scope(client, store):
    saved = store.seed(record(document_ids=["doc-a"]))

    payload = (
        await client.patch(f"{API}/chat/sessions/s1", json={"document_ids": None})
    ).json()

    assert payload["document_ids"] is None
    assert saved.document_ids is None
    assert saved.title == "Saved"


async def test_a_new_session_does_not_remember(client, store):
    payload = (await client.post(f"{API}/chat/sessions", json={})).json()

    assert payload["remember"] is False
    assert store.created[0].remember is False


async def test_patch_turns_memory_on_and_off(client, store):
    saved = store.seed(record(document_ids=["doc-a"]))

    on = (await client.patch(f"{API}/chat/sessions/s1", json={"remember": True})).json()
    assert on["remember"] is True
    assert saved.remember is True
    assert saved.document_ids == ["doc-a"]

    off = (await client.patch(f"{API}/chat/sessions/s1", json={"remember": False})).json()
    assert off["remember"] is False
    assert saved.remember is False


async def test_patching_the_title_leaves_memory_alone(client, store):
    saved = store.seed(record(remember=True))

    payload = (await client.patch(f"{API}/chat/sessions/s1", json={"title": "Q3"})).json()

    assert payload["remember"] is True
    assert saved.remember is True


async def test_patch_rejects_an_empty_title(client, store):
    store.seed(record())

    assert (
        await client.patch(f"{API}/chat/sessions/s1", json={"title": ""})
    ).status_code == 422


async def test_delete_is_a_no_content(client, store):
    store.seed(record())

    response = await client.delete(f"{API}/chat/sessions/s1")

    assert response.status_code == 204
    assert store.removed == ["s1"]


def test_a_title_comes_from_the_first_question():
    assert derive_title("  What drove\n the shift? ") == "What drove the shift?"


def test_a_blank_question_falls_back():
    assert derive_title("   \n ") == "New Chat"


def test_a_long_question_is_truncated_with_an_ellipsis():
    title = derive_title("word " * 40)

    assert len(title) == 60
    assert title.endswith("…")
    assert not title.endswith(" …")
