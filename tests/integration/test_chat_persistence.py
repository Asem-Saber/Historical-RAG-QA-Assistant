import json
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text

from src.agent import rag
from src.agent.llm import Completion
from src.api.main import app
from src.api.routes import chat as route
from src.db.models import ChatMessage, ChatSession, User
from src.db.session import get_sessionmaker

pytestmark = pytest.mark.postgres

API = "http://test/api/v1"


@pytest.fixture(scope="session", autouse=True)
async def require_postgres():
    try:
        async with get_sessionmaker()() as session:
            await session.execute(text("select 1"))
    except Exception as exc:
        pytest.skip(f"postgres unavailable: {exc}")


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def token(client):
    credentials = {"email": f"{uuid.uuid4().hex}@example.com", "password": "a-good-password"}
    response = await client.post(f"{API}/auth/register", json=credentials)
    assert response.status_code == 201, response.text
    yield {"Authorization": f"Bearer {response.json()['access_token']}"}

    async with get_sessionmaker()() as session:
        await session.execute(delete(User).where(User.email == credentials["email"]))
        await session.commit()


@pytest.fixture(autouse=True)
def stub_model(monkeypatch):
    found = [
        rag.Source(
            number=1,
            chunk_id="c1",
            document_id="d1",
            filename="d.pdf",
            content_type="text",
            pages=[4],
            content="alpha",
        )
    ]

    async def retrieve(question, user_id, top_k=8, document_ids=None, **kwargs):
        return found

    async def complete(messages, **kwargs):
        return Completion(text="Alpha [1].", model="m", usage={"total_tokens": 9})

    async def stream(messages, info=None, **kwargs):
        if info is not None:
            info["model"] = "m"
        for piece in ("Alpha ", "[1]."):
            yield piece

    monkeypatch.setattr(rag, "retrieve", retrieve)
    monkeypatch.setattr(rag, "complete", complete)
    monkeypatch.setattr(route, "stream", stream)


async def stored(session_id: str) -> list[tuple[str, str]]:
    async with get_sessionmaker()() as session:
        found = await session.execute(
            select(ChatMessage.role, ChatMessage.content)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at, ChatMessage.id)
        )
        return [(row.role, row.content) for row in found]


async def test_a_question_persists_the_whole_turn(client, token):
    response = await client.post(
        f"{API}/chat", headers=token, json={"question": "What drove the shift?"}
    )

    body = response.json()
    assert response.status_code == 200, response.text
    assert await stored(body["session_id"]) == [
        ("user", "What drove the shift?"),
        ("assistant", "Alpha [1]."),
    ]

    async with get_sessionmaker()() as session:
        saved = await session.get(ChatSession, body["session_id"])
        assert saved.title == "What drove the shift?"


async def test_the_stream_persists_from_its_own_session(client, token):
    async with client.stream(
        "POST", f"{API}/chat/stream", headers=token, json={"question": "why?"}
    ) as response:
        body = "".join([part async for part in response.aiter_text()])

    first = body.strip().split("\n\n")[0].splitlines()
    assert first[0] == "event: start"
    session_id = json.loads(first[1].removeprefix("data: "))["session_id"]

    assert await stored(session_id) == [("user", "why?"), ("assistant", "Alpha [1].")]


async def test_a_second_question_reuses_the_session_and_its_scope(client, token):
    created = await client.post(
        f"{API}/chat/sessions",
        headers=token,
        json={"title": "Q3", "document_ids": ["doc-a"]},
    )
    session_id = created.json()["id"]

    await client.post(
        f"{API}/chat", headers=token, json={"question": "why?", "session_id": session_id}
    )

    assert await stored(session_id) == [("user", "why?"), ("assistant", "Alpha [1].")]

    listed = await client.get(f"{API}/chat/sessions/{session_id}", headers=token)
    assert listed.json()["document_ids"] == ["doc-a"]
    assert [m["role"] for m in listed.json()["messages"]] == ["user", "assistant"]
    assert listed.json()["messages"][1]["sources"][0]["filename"] == "d.pdf"


async def test_another_users_session_is_not_reachable(client, token):
    created = await client.post(f"{API}/chat/sessions", headers=token, json={})
    session_id = created.json()["id"]

    other = {"email": f"{uuid.uuid4().hex}@example.com", "password": "a-good-password"}
    registered = await client.post(f"{API}/auth/register", json=other)
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}

    assert (await client.get(f"{API}/chat/sessions/{session_id}", headers=headers)).status_code == 404
    response = await client.post(
        f"{API}/chat", headers=headers, json={"question": "q", "session_id": session_id}
    )
    assert response.status_code == 404

    async with get_sessionmaker()() as session:
        await session.execute(delete(User).where(User.email == other["email"]))
        await session.commit()
