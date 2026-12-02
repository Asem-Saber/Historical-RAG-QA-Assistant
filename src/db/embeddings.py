import asyncio
import logging
from dataclasses import dataclass
from functools import lru_cache
from itertools import islice
from typing import Iterator, Sequence

import httpx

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


async def embed_dense(
    texts: Sequence[str],
    model: str = EMBEDDING_MODEL,
    dim: int = EMBEDDING_DIM,
    batch_size: int = EMBEDDING_BATCH_SIZE,
) -> list[list[float]]:
    if not texts:
        return []
    if not LLM_API_KEY:
        raise EmbeddingError("LITELLM_MASTER_KEY is not set; cannot reach the embedding endpoint")

    vectors: list[list[float]] = []
    headers = {"Authorization": f"Bearer {LLM_API_KEY}"}

    async with httpx.AsyncClient(timeout=EMBEDDING_TIMEOUT) as client:
        for batch in batched(texts, batch_size):
            payload = {"model": model, "input": batch, "dimensions": dim}
            data = await _post(client, f"{LLM_BASE_URL}/embeddings", payload, headers)

            items = sorted(data["data"], key=lambda d: d.get("index", 0))
            if len(items) != len(batch):
                raise EmbeddingError(
                    f"expected {len(batch)} vectors, got {len(items)}"
                )
            for item in items:
                vector = item["embedding"]
                if len(vector) != dim:
                    raise EmbeddingError(f"expected dim {dim}, got {len(vector)}")
                vectors.append(vector)

    return vectors


async def _post(
    client: httpx.AsyncClient, url: str, payload: dict, headers: dict
) -> dict:
    last: Exception | None = None
    for attempt in range(EMBEDDING_MAX_RETRIES):
        try:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
            if attempt + 1 < EMBEDDING_MAX_RETRIES:
                await asyncio.sleep(2**attempt)
    raise EmbeddingError(f"embedding request failed: {last}") from last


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