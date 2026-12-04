from types import SimpleNamespace

import pytest

from src.db import embeddings
from src.db.embeddings import EmbeddingError, SparseVector, batched, embed_dense


@pytest.fixture
def stub_endpoint(monkeypatch):
    def install(vectors: list[tuple[int, list[float]]]):
        captured: dict = {}

        async def create(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                data=[
                    SimpleNamespace(index=index, embedding=vector)
                    for index, vector in vectors
                ]
            )

        monkeypatch.setattr(
            embeddings,
            "client",
            lambda: SimpleNamespace(embeddings=SimpleNamespace(create=create)),
        )
        return captured

    return install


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


async def test_missing_api_key_raises():
    with pytest.raises(EmbeddingError, match="LITELLM_MASTER_KEY"):
        await embed_dense(["anything"])


async def test_dimension_mismatch_is_rejected(stub_endpoint):
    stub_endpoint([(0, [0.0] * 8)])
    with pytest.raises(EmbeddingError, match="dim"):
        await embed_dense(["x"], dim=1024)


async def test_count_mismatch_is_rejected(stub_endpoint):
    stub_endpoint([(0, [0.0] * 4)])
    with pytest.raises(EmbeddingError, match="expected 2 vectors"):
        await embed_dense(["a", "b"], dim=4)


async def test_vectors_are_returned_in_request_order(stub_endpoint):
    stub_endpoint([(1, [1.0, 1.0]), (0, [0.0, 0.0])])
    assert await embed_dense(["a", "b"], dim=2) == [[0.0, 0.0], [1.0, 1.0]]


async def test_the_requested_dimension_reaches_the_endpoint(stub_endpoint):
    captured = stub_endpoint([(0, [0.0] * 3)])
    await embed_dense(["a"], dim=3)
    assert captured["dimensions"] == 3


def test_sparse_vector_shape():
    vector = SparseVector(indices=[3, 9], values=[0.5, 1.5])
    assert len(vector.indices) == len(vector.values)
