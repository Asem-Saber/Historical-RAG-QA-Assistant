import pytest

from src.db.embeddings import EmbeddingError, SparseVector, batched, embed_dense


@pytest.fixture
def api_key(monkeypatch):
    # Without this the credential guard fires before the logic under test,
    # which passes locally off .env and fails in CI where there is none.
    monkeypatch.setattr("src.db.embeddings.LLM_API_KEY", "test-key")


def test_batched_splits_evenly():
    assert list(batched([1, 2, 3, 4, 5, 6], 2)) == [[1, 2], [3, 4], [5, 6]]


def test_batched_keeps_the_remainder():
    assert list(batched([1, 2, 3, 4, 5], 2)) == [[1, 2], [3, 4], [5]]


def test_batched_on_empty_yields_nothing():
    assert list(batched([], 10)) == []


def test_batched_larger_than_input():
    assert list(batched([1, 2], 10)) == [[1, 2]]


async def test_empty_input_skips_the_network():
    assert await embed_dense([]) == []


async def test_missing_api_key_raises(monkeypatch):
    monkeypatch.setattr("src.db.embeddings.LLM_API_KEY", "")
    with pytest.raises(EmbeddingError, match="LITELLM_MASTER_KEY"):
        await embed_dense(["anything"])


async def test_dimension_mismatch_is_rejected(monkeypatch, api_key):
    async def fake_post(client, url, payload, headers):
        return {"data": [{"index": 0, "embedding": [0.0] * 8}]}

    monkeypatch.setattr("src.db.embeddings._post", fake_post)
    with pytest.raises(EmbeddingError, match="dim"):
        await embed_dense(["x"], dim=1024)


async def test_count_mismatch_is_rejected(monkeypatch, api_key):
    async def fake_post(client, url, payload, headers):
        return {"data": [{"index": 0, "embedding": [0.0] * 4}]}

    monkeypatch.setattr("src.db.embeddings._post", fake_post)
    with pytest.raises(EmbeddingError, match="expected 2 vectors"):
        await embed_dense(["a", "b"], dim=4)


async def test_vectors_are_returned_in_request_order(monkeypatch, api_key):
    async def fake_post(client, url, payload, headers):
        return {
            "data": [
                {"index": 1, "embedding": [1.0, 1.0]},
                {"index": 0, "embedding": [0.0, 0.0]},
            ]
        }

    monkeypatch.setattr("src.db.embeddings._post", fake_post)
    assert await embed_dense(["a", "b"], dim=2) == [[0.0, 0.0], [1.0, 1.0]]


def test_sparse_vector_shape():
    vector = SparseVector(indices=[3, 9], values=[0.5, 1.5])
    assert len(vector.indices) == len(vector.values)
