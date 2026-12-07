import pytest

from src.agent import prompts, rag
from src.agent.llm import Completion
from src.agent.rag import Answer, Source


def hit(number: int, content: str, score: float = 0.5, document_id: str = "doc1") -> dict:
    return {
        "id": f"point-{number}",
        "score": score,
        "document_id": document_id,
        "content": content,
        "content_type": "text",
        "pages": [number],
        "heading_path": ["Section", f"{number}"],
        "image_path": None,
    }


@pytest.fixture
def no_db(monkeypatch):
    async def filenames(document_ids):
        return {d: f"{d}.pdf" for d in document_ids}

    monkeypatch.setattr(rag, "_filenames", filenames)


@pytest.fixture
def stub_search(monkeypatch):
    captured: dict = {}

    def install(hits: list[dict]):
        async def search(question, user_id, limit, document_ids=None):
            captured.update(
                question=question, user_id=user_id, limit=limit, document_ids=document_ids
            )
            return hits

        monkeypatch.setattr(rag.qdrant, "search", search)
        return captured

    return install


@pytest.fixture
def stub_llm(monkeypatch):
    seen: dict = {}

    def install(text: str = "An answer [1]."):
        async def complete(messages, **kwargs):
            seen["messages"] = messages
            return Completion(text=text, model="chat", usage={"total_tokens": 10})

        monkeypatch.setattr(rag, "complete", complete)
        return seen

    return install


def test_format_source_includes_pages_and_section():
    rendered = prompts.format_source(2, ["Chapter 1", "Method"], [4, 5], "body text")
    assert rendered.startswith("[2] pages 4, 5 — Chapter 1 > Method")
    assert "body text" in rendered


def test_format_source_without_a_section_or_pages():
    rendered = prompts.format_source(1, [], [], "body")
    assert rendered.startswith("[1] page unknown")


def test_cited_parses_the_markers():
    answer = Answer(question="q", text="Alpha [2] and beta [1][2]. Also [10].")
    assert answer.cited == [1, 2, 10]


def test_cited_on_an_uncited_answer():
    assert Answer(question="q", text="No markers here.").cited == []


def test_budget_keeps_the_first_chunks_that_fit(monkeypatch):
    monkeypatch.setattr(rag, "count_tokens", lambda text: 100)
    hits = [hit(i, f"chunk {i}") for i in range(1, 11)]

    # three fit: a fourth would take the running total to 400
    assert len(rag._fit_to_budget(hits, 350)) == 3


def test_budget_always_keeps_at_least_one(monkeypatch):
    monkeypatch.setattr(rag, "count_tokens", lambda text: 10_000)
    assert len(rag._fit_to_budget([hit(1, "huge")], 100)) == 1


async def test_no_results_skips_the_model(stub_search, stub_llm, no_db):
    stub_search([])
    seen = stub_llm()

    result = await rag.answer("anything", user_id="u1")

    assert result.grounded is False
    assert result.text == prompts.NO_CONTEXT
    assert result.sources == []
    assert "messages" not in seen, "the model should not be called with no context"


async def test_sources_are_numbered_from_one(stub_search, stub_llm, no_db):
    stub_search([hit(1, "alpha", 0.9), hit(2, "beta", 0.8)])
    stub_llm()

    result = await rag.answer("q", user_id="u1")

    assert [s.number for s in result.sources] == [1, 2]
    assert [s.content for s in result.sources] == ["alpha", "beta"]
    assert result.sources[0].filename == "doc1.pdf"


async def test_the_prompt_carries_every_source(stub_search, stub_llm, no_db):
    stub_search([hit(1, "alpha"), hit(2, "beta")])
    seen = stub_llm()

    await rag.answer("why?", user_id="u1")

    system, user = seen["messages"]
    assert system["role"] == "system"
    assert "only the numbered sources" in system["content"]
    assert "[1] pages 1" in user["content"]
    assert "[2] pages 2" in user["content"]
    assert user["content"].rstrip().endswith("Question: why?")


def test_no_history_leaves_the_prompt_two_messages():
    messages = rag.build_messages("why?", [Source(1, "c1", "doc1", "a.pdf", "text")])

    assert [m["role"] for m in messages] == ["system", "user"]
    assert prompts.MEMORY not in messages[0]["content"]


def test_history_becomes_turns_before_the_question():
    messages = rag.build_messages(
        "and the second one?",
        [Source(1, "c1", "doc1", "a.pdf", "text")],
        history=[("user", "what was the first?"), ("assistant", "The first was alpha [1].")],
    )

    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert prompts.MEMORY in messages[0]["content"]
    assert messages[1]["content"] == "what was the first?"
    assert messages[3]["content"].rstrip().endswith("Question: and the second one?")


def test_old_citations_are_stripped_from_remembered_answers():
    messages = rag.build_messages(
        "go on",
        [Source(1, "c1", "doc1", "a.pdf", "text")],
        history=[("assistant", "Margin rose [1] on freight [2][3].")],
    )

    assert messages[1]["content"] == "Margin rose on freight."


def test_a_remembered_question_keeps_its_own_brackets():
    messages = rag.build_messages(
        "go on",
        [Source(1, "c1", "doc1", "a.pdf", "text")],
        history=[("user", "what does [2] mean?")],
    )

    assert messages[1]["content"] == "what does [2] mean?"


async def test_min_score_drops_weak_hits(stub_search, no_db):
    stub_search([hit(1, "good", 0.9), hit(2, "noise", 0.01)])

    kept = await rag.retrieve("q", user_id="u1", min_score=0.0)
    assert len(kept) == 2

    filtered = await rag.retrieve("q", user_id="u1", min_score=0.5)
    assert [s.content for s in filtered] == ["good"]
    assert filtered[0].number == 1


async def test_tenant_and_document_filters_reach_the_search(stub_search, stub_llm, no_db):
    captured = stub_search([hit(1, "alpha")])
    stub_llm()

    await rag.answer("q", user_id="user-7", top_k=3, document_ids=["doc-a"])

    assert captured["user_id"] == "user-7"
    assert captured["limit"] == 3
    assert captured["document_ids"] == ["doc-a"]


async def test_answer_serialises(stub_search, stub_llm, no_db):
    stub_search([hit(1, "alpha")])
    stub_llm("Grounded [1].")

    payload = (await rag.answer("q", user_id="u1")).to_dict()

    assert payload["answer"] == "Grounded [1]."
    assert payload["grounded"] is True
    assert payload["sources"][0]["number"] == 1
    assert payload["model"] == "chat"


async def test_a_picture_chunk_carries_a_relative_asset_path(stub_search, no_db):
    picture = hit(1, "a chart")
    picture["image_path"] = "s3://rag-uploads/u1/doc1/images/picture-3.png"
    stub_search([picture])

    found = await rag.retrieve("q", user_id="u1")

    assert found[0].image_path == "images/picture-3.png"


@pytest.mark.parametrize(
    "uri",
    [
        "s3://rag-uploads/someone-else/doc1/images/picture-3.png",
        "s3://rag-uploads/u1/other-doc/images/picture-3.png",
        "s3://",
        None,
    ],
)
async def test_an_asset_outside_the_document_is_dropped(stub_search, no_db, uri):
    picture = hit(1, "a chart")
    picture["image_path"] = uri
    stub_search([picture])

    found = await rag.retrieve("q", user_id="u1")

    assert found[0].image_path is None


def test_source_round_trips():
    source = Source(
        number=1,
        chunk_id="c1",
        document_id="d1",
        filename="a.pdf",
        content_type="text",
        pages=[3],
        heading_path=["A"],
        score=0.5,
        content="body",
    )
    assert source.to_dict()["pages"] == [3]


def test_a_source_with_an_image_is_marked_as_having_a_figure():
    with_figure = prompts.format_source(3, [], [2], "body", has_figure=True)
    without = prompts.format_source(3, [], [2], "body")

    assert "with figure" in with_figure.splitlines()[0]
    assert "with figure" not in without


def test_build_messages_marks_only_the_sources_that_carry_an_image():
    sources = [
        Source(1, "c1", "doc1", "a.pdf", "text"),
        Source(2, "c2", "doc1", "a.pdf", "picture", image_path="images/picture-1.png"),
    ]

    rendered = rag.build_messages("q", sources)[-1]["content"]

    assert "[1] page unknown\n" in rendered
    assert "[2] page unknown — with figure" in rendered


def test_a_figure_marker_is_stripped_from_a_remembered_answer():
    assert prompts.strip_citations("See it [figure:2]. Also [1].") == "See it. Also."
