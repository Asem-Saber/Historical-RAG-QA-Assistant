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
async def client():
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
async def anonymous():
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
    assert names == ["sources", "token", "token", "done"]

    parsed = dict(events(body)[:1] + events(body)[-1:])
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
    assert [name for name, _ in parsed] == ["sources", "token", "done"]
    assert parsed[1][1]["text"] == prompts.NO_CONTEXT
    assert parsed[2][1]["grounded"] is False


async def test_a_mid_stream_failure_becomes_an_error_event(
    client, stub_retrieve, stub_stream
):
    stub_retrieve([source(1)])
    stub_stream(["partial "], error=RateLimited("quota gone"))

    async with client.stream("POST", f"{API}/chat/stream", json={"question": "q"}) as r:
        assert r.status_code == 200
        body = "".join([part async for part in r.aiter_text()])

    parsed = events(body)
    assert [name for name, _ in parsed] == ["sources", "token", "error"]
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

    assert [name for name, _ in events(body)] == ["sources", "token", "done"]
    assert events(body)[1][1]["text"] == "line one\nline two"
