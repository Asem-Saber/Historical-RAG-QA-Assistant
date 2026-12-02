import uuid

import pytest

from src.db import qdrant
from src.db.embeddings import embed
from src.ingestion.elements import Chunk, ChunkKind

pytestmark = pytest.mark.qdrant

COLLECTION = f"test_{uuid.uuid4().hex[:8]}"

TEXTS = [
    "Multi-head attention projects queries, keys and values h times.",
    "The encoder is composed of a stack of six identical layers.",
    "Quarterly revenue grew twelve percent against the prior year.",
]


def chunk(user_id: str, document_id: str, index: int, text: str) -> Chunk:
    return Chunk(
        document_id=document_id,
        user_id=user_id,
        index=index,
        kind=ChunkKind.TEXT,
        text=text,
        raw_text=text,
        heading_path=["Section"],
        pages=[index + 1],
        element_refs=[f"#/texts/{index}"],
        n_tokens=len(text.split()),
    )


@pytest.fixture(scope="module", autouse=True)
async def collection():
    try:
        await qdrant.ensure_collection(COLLECTION)
        await embed(["probe"])
    except Exception as exc:
        pytest.skip(f"qdrant or embedding endpoint unavailable: {exc}")
    yield COLLECTION
    await qdrant.get_client().delete_collection(COLLECTION)


@pytest.fixture
async def indexed():
    alice = [chunk("alice", "doc-a", i, t) for i, t in enumerate(TEXTS)]
    bob = [chunk("bob", "doc-b", 0, TEXTS[0])]
    await qdrant.index_chunks(alice, COLLECTION)
    await qdrant.index_chunks(bob, COLLECTION)
    yield alice, bob
    await qdrant.delete_document("alice", "doc-a", COLLECTION)
    await qdrant.delete_document("bob", "doc-b", COLLECTION)


async def test_collection_has_dual_vectors_and_idf():
    from qdrant_client import models

    info = await qdrant.get_client().get_collection(COLLECTION)
    assert info.config.params.vectors[qdrant.DENSE].size == qdrant.EMBEDDING_DIM
    assert info.config.params.vectors[qdrant.DENSE].distance == models.Distance.COSINE
    assert info.config.params.sparse_vectors[qdrant.SPARSE].modifier == models.Modifier.IDF


async def test_index_and_count(indexed):
    alice, bob = indexed
    assert await qdrant.count("alice", collection=COLLECTION) == len(alice)
    assert await qdrant.count("bob", collection=COLLECTION) == len(bob)


async def test_reindexing_is_idempotent(indexed):
    alice, _ = indexed
    await qdrant.index_chunks(alice, COLLECTION)
    assert await qdrant.count("alice", collection=COLLECTION) == len(alice)


async def test_search_ranks_the_relevant_chunk_first(indexed):
    hits = await qdrant.search(
        "how does multi head attention work", "alice", limit=2, collection=COLLECTION
    )
    assert hits
    assert "Multi-head attention" in hits[0]["content"]
    assert hits[0]["page_number"] == 1
    assert hits[0]["heading_path"] == ["Section"]


async def test_search_is_scoped_to_one_tenant(indexed):
    hits = await qdrant.search("attention", "bob", limit=10, collection=COLLECTION)
    assert hits
    assert {h["user_id"] for h in hits} == {"bob"}


async def test_search_can_be_scoped_to_one_document(indexed):
    hits = await qdrant.search(
        "attention", "alice", limit=10, document_ids=["nope"], collection=COLLECTION
    )
    assert hits == []


async def test_delete_document_removes_only_that_tenant(indexed):
    await qdrant.delete_document("alice", "doc-a", COLLECTION)
    assert await qdrant.count("alice", collection=COLLECTION) == 0
    assert await qdrant.count("bob", collection=COLLECTION) == 1


async def test_upsert_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        await qdrant.upsert_chunks([chunk("a", "d", 0, "x")], [], [], COLLECTION)


async def test_index_empty_is_zero():
    assert await qdrant.index_chunks([], COLLECTION) == 0
