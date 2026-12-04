import asyncio
import logging
from dataclasses import dataclass
from functools import lru_cache
from itertools import islice
from typing import Iterator, Sequence

from openai import AsyncOpenAI, OpenAIError

from src.core.config import (
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_DIM,
    EMBEDDING_MAX_RETRIES,
    EMBEDDING_MODEL,
    EMBEDDING_TIMEOUT,
    LLM_API_KEY,
    LLM_BASE_URL,
    SPARSE_MODEL,
)

log = logging.getLogger(__name__)


class EmbeddingError(Exception):
    pass


@dataclass(slots=True)
class SparseVector:
    indices: list[int]
    values: list[float]


def batched(items: Sequence, size: int) -> Iterator[list]:
    iterator = iter(items)
    while batch := list(islice(iterator, size)):
        yield batch


@lru_cache(maxsize=2)
def _client(api_key: str) -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url=LLM_BASE_URL,
        api_key=api_key,
        timeout=EMBEDDING_TIMEOUT,
        max_retries=max(0, EMBEDDING_MAX_RETRIES),
    )


def client() -> AsyncOpenAI:
    if not LLM_API_KEY:
        raise EmbeddingError(
            "LITELLM_MASTER_KEY is not set; cannot reach the embedding endpoint"
        )
    return _client(LLM_API_KEY)


async def embed_dense(
    texts: Sequence[str],
    model: str = EMBEDDING_MODEL,
    dim: int = EMBEDDING_DIM,
    batch_size: int = EMBEDDING_BATCH_SIZE,
) -> list[list[float]]:
    if not texts:
        return []

    endpoint = client()
    vectors: list[list[float]] = []

    for batch in batched(texts, batch_size):
        try:
            response = await endpoint.embeddings.create(
                model=model,
                input=batch,
                dimensions=dim,
                encoding_format="float",
            )
        except OpenAIError as exc:
            raise EmbeddingError(f"embedding request failed: {exc}") from exc

        items = sorted(response.data, key=lambda item: item.index)
        if len(items) != len(batch):
            raise EmbeddingError(f"expected {len(batch)} vectors, got {len(items)}")
        for item in items:
            if len(item.embedding) != dim:
                raise EmbeddingError(f"expected dim {dim}, got {len(item.embedding)}")
            vectors.append(list(item.embedding))

    return vectors


@lru_cache(maxsize=1)
def get_sparse_model():
    from fastembed import SparseTextEmbedding

    return SparseTextEmbedding(SPARSE_MODEL)


def _embed_sparse_sync(texts: Sequence[str]) -> list[SparseVector]:
    out: list[SparseVector] = []
    for embedding in get_sparse_model().embed(list(texts)):
        out.append(
            SparseVector(
                indices=[int(i) for i in embedding.indices],
                values=[float(v) for v in embedding.values],
            )
        )
    return out


async def embed_sparse(texts: Sequence[str]) -> list[SparseVector]:
    if not texts:
        return []
    return await asyncio.to_thread(_embed_sparse_sync, texts)


async def embed(texts: Sequence[str]) -> tuple[list[list[float]], list[SparseVector]]:
    dense, sparse = await asyncio.gather(embed_dense(texts), embed_sparse(texts))
    return dense, sparse


def warm_sparse_model() -> None:
    get_sparse_model()