import json
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from src.agent import prompts, rag
from src.agent.llm import Completion, RateLimited
from src.api.dependencies import get_current_user
from src.api.main import app
from src.api.routes import chat as route

API = "http://test/api/v1"


def source(number: int, content: str = "body") -> rag.Source:
    return rag.Source(
        number=number,
        chunk_id=f"c{number}",
        document_id="doc1",
        filename="doc1.pdf",
        content_type="text",
        pages=[number],
        heading_path=["Section"],
        score=0.9,
        content=content,
    )


def events(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.strip().split("\n\n"):
        lines = block.splitlines()
        name = lines[0].removeprefix("event: ")
        out.append((name, json.loads(lines[1].removeprefix("data: "))))
    return out


@pytest.fixture
def chat_store(monkeypatch):
    store = SimpleNamespace(sessions={}, messages=[], created=[], touched=[])

    async def get(db, session_id, user_id):
        found = store.sessions.get(session_id)
        return found if found is not None and found.user_id == user_id else None

    async def create(db, user_id, title=None, document_ids=None, remember=False):
        record = SimpleNamespace(
            id=f"s{len(store.sessions) + 1}",
            user_id=user_id,
            title=title or "New Chat",
            document_ids=list(document_ids) if document_ids is not None else None,
            remember=remember,
        )
        store.sessions[record.id] = record
        store.created.append(record)
        return record

    async def add_message(db, session_id, role, content, sources=None):
        store.messages.append(
            SimpleNamespace(
                session_id=session_id, role=role, content=content, sources=sources
            )
        )

    async def touch(db, session_id):
        store.touched.append(session_id)

    async def recent_messages(db, session_id, limit=8):
        owned = [m for m in store.messages if m.session_id == session_id]
        return owned[-limit:]

    async def persist_answer(session_id, text, sources=None):
        await add_message(None, session_id, "assistant", text, sources=sources)
        await touch(None, session_id)

    for name, fn in (
        ("get", get),
        ("create", create),
        ("add_message", add_message),
        ("touch", touch),
        ("recent_messages", recent_messages),
    ):
        monkeypatch.setattr(route.chats, name, fn)
    monkeypatch.setattr(route, "persist_answer", persist_answer)

    def seed(session_id, user_id="u1", title="Saved", document_ids=None, remember=False):
        record = SimpleNamespace(
            id=session_id,
            user_id=user_id,
            title=title,
            document_ids=document_ids,
            remember=remember,
        )
        store.sessions[session_id] = record
        return record

    store.seed = seed
    return store


@pytest.fixture
async def client(stub_db, chat_store):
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


@pytest.fixture
def stub_retrieve(monkeypatch):
    def install(sources: list[rag.Source] | Exception):
        captured: dict = {}

        async def retrieve(question, user_id, top_k=8, document_ids=None, **kwargs):
            captured.update(
                question=question,
                user_id=user_id,
                top_k=top_k,
                document_ids=document_ids,
            )
            if isinstance(sources, Exception):
                raise sources
            return sources

        monkeypatch.setattr(rag, "retrieve", retrieve)
        return captured

    return install


@pytest.fixture
def stub_complete(monkeypatch):
    def install(result):
        async def complete(messages, **kwargs):
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(rag, "complete", complete)

    return install


@pytest.fixture
def stub_stream(monkeypatch):
    def install(pieces, error=None):
        async def stream(messages, info=None, **kwargs):
            if info is not None:
                info["model"] = "upstream/model"
            for piece in pieces:
                yield piece
            if error is not None:
                raise error
            if info is not None:
                info["usage"] = {"total_tokens": 20, "cost": 1e-06}

        monkeypatch.setattr(route, "stream", stream)

    return install


async def test_chat_needs_authentication(anonymous):
    response = await anonymous.post(f"{API}/chat", json={"question": "hi"})
    assert response.status_code == 401


async def test_empty_question_is_rejected(client):
    assert (await client.post(f"{API}/chat", json={"question": ""})).status_code == 422


async def test_top_k_above_the_cap_is_rejected(client):
    response = await client.post(f"{API}/chat", json={"question": "q", "top_k": 500})
    assert response.status_code == 422


async def test_no_sources_skips_the_model(client, stub_retrieve, stub_complete):
    stub_retrieve([])
    stub_complete(AssertionError("the model should not be called"))

    payload = (await client.post(f"{API}/chat", json={"question": "q"})).json()

    assert payload["grounded"] is False
    assert payload["answer"] == prompts.NO_CONTEXT
    assert payload["sources"] == []


async def test_chat_returns_the_answer_with_sources(client, stub_retrieve, stub_complete):
    stub_retrieve([source(1, "alpha"), source(2, "beta")])
    stub_complete(Completion(text="Alpha [1].", model="m", usage={"total_tokens": 9}))

    payload = (await client.post(f"{API}/chat", json={"question": "q"})).json()

    assert payload["answer"] == "Alpha [1]."
    assert payload["grounded"] is True
    assert payload["cited"] == [1]
    assert payload["model"] == "m"
    assert [s["number"] for s in payload["sources"]] == [1, 2]
    assert payload["sources"][0]["content"] == "alpha"


async def test_the_request_filters_reach_retrieval(client, stub_retrieve, stub_complete):
    captured = stub_retrieve([source(1)])
    stub_complete(Completion(text="ok [1]", model="m"))

    await client.post(
        f"{API}/chat",
        json={"question": "why?", "top_k": 3, "document_ids": ["doc-a"]},
    )

    assert captured["user_id"] == "u1"
    assert captured["top_k"] == 3
    assert captured["document_ids"] == ["doc-a"]


async def test_rate_limited_upstream_maps_to_429(client, stub_retrieve, stub_complete):
    stub_retrieve([source(1)])
    stub_complete(RateLimited("slow down"))

    response = await client.post(f"{API}/chat", json={"question": "q"})

    assert response.status_code == 429
    assert "slow down" not in response.text


async def test_stream_sends_sources_then_tokens_then_done(
    client, stub_retrieve, stub_stream
):
    stub_retrieve([source(1, "alpha")])
    stub_stream(["One ", "[1]."])

    async with client.stream("POST", f"{API}/chat/stream", json={"question": "q"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join([part async for part in r.aiter_text()])

    names = [name for name, _ in events(body)]
    assert names == ["start", "sources", "token", "token", "done"]

    parsed = dict(events(body))
    assert parsed["sources"]["sources"][0]["number"] == 1
    assert parsed["done"]["cited"] == [1]
    assert parsed["done"]["model"] == "upstream/model"
    assert parsed["done"]["usage"]["total_tokens"] == 20


async def test_stream_without_sources_refuses_without_the_model(
    client, stub_retrieve, stub_stream
):
    stub_retrieve([])
    stub_stream(["should not be sent"])

    async with client.stream("POST", f"{API}/chat/stream", json={"question": "q"}) as r:
        body = "".join([part async for part in r.aiter_text()])

    parsed = events(body)
    assert [name for name, _ in parsed] == ["start", "sources", "token", "done"]
    assert parsed[2][1]["text"] == prompts.NO_CONTEXT
    assert parsed[3][1]["grounded"] is False


async def test_a_mid_stream_failure_becomes_an_error_event(
    client, stub_retrieve, stub_stream
):
    stub_retrieve([source(1)])
    stub_stream(["partial "], error=RateLimited("quota gone"))

    async with client.stream("POST", f"{API}/chat/stream", json={"question": "q"}) as r:
        assert r.status_code == 200
        body = "".join([part async for part in r.aiter_text()])

    parsed = events(body)
    assert [name for name, _ in parsed] == ["start", "sources", "token", "error"]
    assert "quota gone" not in body


async def test_retrieval_failure_is_a_status_not_a_stream(client, stub_retrieve):
    stub_retrieve(RateLimited("embedding quota"))

    response = await client.post(f"{API}/chat/stream", json={"question": "q"})

    assert response.status_code == 429


async def test_newlines_in_tokens_stay_one_event(client, stub_retrieve, stub_stream):
    stub_retrieve([source(1)])
    stub_stream(["line one\nline two"])

    async with client.stream("POST", f"{API}/chat/stream", json={"question": "q"}) as r:
        body = "".join([part async for part in r.aiter_text()])

    assert [name for name, _ in events(body)] == ["start", "sources", "token", "done"]
    assert events(body)[2][1]["text"] == "line one\nline two"


async def test_a_question_without_a_session_opens_one(
    client, chat_store, stub_retrieve, stub_complete
):
    stub_retrieve([source(1)])
    stub_complete(Completion(text="ok [1]", model="m"))

    payload = (
        await client.post(f"{API}/chat", json={"question": "  What drove   the shift? "})
    ).json()

    created = chat_store.created[0]
    assert payload["session_id"] == created.id
    assert created.title == "What drove the shift?"


async def test_an_unknown_session_is_not_found(client, chat_store, stub_retrieve):
    stub_retrieve([source(1)])

    response = await client.post(
        f"{API}/chat", json={"question": "q", "session_id": "missing"}
    )

    assert response.status_code == 404
    assert chat_store.messages == []


async def test_another_users_session_is_not_found(client, chat_store, stub_retrieve):
    chat_store.seed("s9", user_id="u2")
    stub_retrieve([source(1)])

    response = await client.post(
        f"{API}/chat", json={"question": "q", "session_id": "s9"}
    )

    assert response.status_code == 404


async def test_an_explicit_scope_is_stored_on_the_session(
    client, chat_store, stub_retrieve, stub_complete
):
    saved = chat_store.seed("s1", document_ids=["old"])
    captured = stub_retrieve([source(1)])
    stub_complete(Completion(text="ok [1]", model="m"))

    await client.post(
        f"{API}/chat",
        json={"question": "q", "session_id": "s1", "document_ids": ["doc-a"]},
    )

    assert captured["document_ids"] == ["doc-a"]
    assert saved.document_ids == ["doc-a"]


async def test_an_omitted_scope_reuses_the_session_scope(
    client, chat_store, stub_retrieve, stub_complete
):
    chat_store.seed("s1", document_ids=["doc-b"])
    captured = stub_retrieve([source(1)])
    stub_complete(Completion(text="ok [1]", model="m"))

    await client.post(f"{API}/chat", json={"question": "q", "session_id": "s1"})

    assert captured["document_ids"] == ["doc-b"]


async def test_an_explicit_null_scope_clears_the_session_scope(
    client, chat_store, stub_retrieve, stub_complete
):
    saved = chat_store.seed("s1", document_ids=["doc-b"])
    captured = stub_retrieve([source(1)])
    stub_complete(Completion(text="ok [1]", model="m"))

    await client.post(
        f"{API}/chat",
        json={"question": "q", "session_id": "s1", "document_ids": None},
    )

    assert captured["document_ids"] is None
    assert saved.document_ids is None


async def test_both_turns_are_persisted(
    client, chat_store, stub_retrieve, stub_complete
):
    stub_retrieve([source(1, "alpha")])
    stub_complete(Completion(text="Alpha [1].", model="m"))

    await client.post(f"{API}/chat", json={"question": "why?"})

    assert [(m.role, m.content) for m in chat_store.messages] == [
        ("user", "why?"),
        ("assistant", "Alpha [1]."),
    ]
    assert chat_store.messages[1].sources[0]["content"] == "alpha"


async def test_a_failed_completion_leaves_only_the_question(
    client, chat_store, stub_retrieve, stub_complete
):
    stub_retrieve([source(1)])
    stub_complete(RateLimited("slow down"))

    response = await client.post(f"{API}/chat", json={"question": "q"})

    assert response.status_code == 429
    assert [m.role for m in chat_store.messages] == ["user"]


async def test_stream_announces_the_session_before_the_sources(
    client, chat_store, stub_retrieve, stub_stream
):
    stub_retrieve([source(1)])
    stub_stream(["One ", "[1]."])

    async with client.stream(
        "POST", f"{API}/chat/stream", json={"question": "What drove the shift?"}
    ) as r:
        body = "".join([part async for part in r.aiter_text()])

    name, payload = events(body)[0]
    assert name == "start"
    assert payload == {
        "session_id": chat_store.created[0].id,
        "title": "What drove the shift?",
    }


async def test_stream_persists_the_answer_with_its_sources(
    client, chat_store, stub_retrieve, stub_stream
):
    stub_retrieve([source(1, "alpha")])
    stub_stream(["One ", "[1]."])

    async with client.stream("POST", f"{API}/chat/stream", json={"question": "q"}) as r:
        await r.aread()

    assert [(m.role, m.content) for m in chat_store.messages] == [
        ("user", "q"),
        ("assistant", "One [1]."),
    ]
    assert chat_store.messages[1].sources[0]["content"] == "alpha"


async def test_a_mid_stream_failure_persists_nothing(
    client, chat_store, stub_retrieve, stub_stream
):
    stub_retrieve([source(1)])
    stub_stream(["partial "], error=RateLimited("quota gone"))

    async with client.stream("POST", f"{API}/chat/stream", json={"question": "q"}) as r:
        await r.aread()

    assert [m.role for m in chat_store.messages] == ["user"]


@pytest.fixture
def seen_messages(monkeypatch):
    captured: dict = {}

    async def complete(messages, **kwargs):
        captured["messages"] = messages
        return Completion(text="ok", model="m", usage={})

    monkeypatch.setattr(rag, "complete", complete)
    return captured


async def test_a_session_without_memory_sends_no_history(
    client, chat_store, stub_retrieve, seen_messages
):
    chat_store.seed("s1", remember=False)
    chat_store.messages.append(
        SimpleNamespace(session_id="s1", role="user", content="earlier", sources=None)
    )
    stub_retrieve([source(1)])

    await client.post(f"{API}/chat", json={"question": "q", "session_id": "s1"})

    roles = [m["role"] for m in seen_messages["messages"]]
    assert roles == ["system", "user"]
    assert "earlier" not in seen_messages["messages"][1]["content"]


async def test_a_remembering_session_sends_prior_turns(
    client, chat_store, stub_retrieve, seen_messages
):
    chat_store.seed("s1", remember=True)
    chat_store.messages.extend(
        [
            SimpleNamespace(session_id="s1", role="user", content="earlier", sources=None),
            SimpleNamespace(
                session_id="s1", role="assistant", content="before [1].", sources=None
            ),
        ]
    )
    stub_retrieve([source(1)])

    await client.post(f"{API}/chat", json={"question": "q", "session_id": "s1"})

    messages = seen_messages["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert messages[1]["content"] == "earlier"
    assert messages[2]["content"] == "before."
    assert prompts.MEMORY in messages[0]["content"]


async def test_history_stops_at_another_sessions_messages(
    client, chat_store, stub_retrieve, seen_messages
):
    chat_store.seed("s1", remember=True)
    chat_store.messages.append(
        SimpleNamespace(session_id="s2", role="user", content="not mine", sources=None)
    )
    stub_retrieve([source(1)])

    await client.post(f"{API}/chat", json={"question": "q", "session_id": "s1"})

    assert [m["role"] for m in seen_messages["messages"]] == ["system", "user"]


async def test_a_brand_new_session_has_no_history_to_send(
    client, chat_store, stub_retrieve, seen_messages
):
    stub_retrieve([source(1)])

    await client.post(f"{API}/chat", json={"question": "q"})

    assert [m["role"] for m in seen_messages["messages"]] == ["system", "user"]
