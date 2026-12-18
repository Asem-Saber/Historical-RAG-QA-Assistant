import logging
from functools import lru_cache
from typing import Any, Sequence

from qdrant_client import AsyncQdrantClient, models

from src.core.config import EMBEDDING_DIM, QDRANT_COLLECTION, QDRANT_URL
from src.db.embeddings import SparseVector, batched, embed
from src.ingestion.elements import Chunk

log = logging.getLogger(__name__)

DENSE = "dense"
SPARSE = "sparse"
UPSERT_BATCH = 64
INDEXED_FIELDS = ("user_id", "document_id")


@lru_cache(maxsize=1)
def get_client() -> AsyncQdrantClient:
    return AsyncQdrantClient(url=QDRANT_URL, check_compatibility=False)


async def ensure_collection(
    collection: str = QDRANT_COLLECTION, dim: int = EMBEDDING_DIM
) -> None:
    client = get_client()

    if not await client.collection_exists(collection):
        await client.create_collection(
            collection_name=collection,
            vectors_config={
                DENSE: models.VectorParams(size=dim, distance=models.Distance.COSINE)
            },
            sparse_vectors_config={
                SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)
            },
        )

    for field in INDEXED_FIELDS:
        try:
            await client.create_payload_index(
                collection_name=collection,
                field_name=field,
                field_schema=models.PayloadSchemaType.KEYWORD,
            )
        except Exception:
            log.debug("payload index on %s already present", field)


def tenant_filter(
    user_id: str, document_ids: Sequence[str] | None = None
) -> models.Filter:
    must: list[models.Condition] = [
        models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id))
    ]
    if document_ids:
        must.append(
            models.FieldCondition(
                key="document_id", match=models.MatchAny(any=list(document_ids))
            )
        )
    return models.Filter(must=must)


def _to_point(chunk: Chunk, dense: list[float], sparse: SparseVector) -> models.PointStruct:
    return models.PointStruct(
        id=chunk.point_id,
        vector={
            DENSE: dense,
            SPARSE: models.SparseVector(indices=sparse.indices, values=sparse.values),
        },
        payload=chunk.to_payload(),
    )


async def upsert_chunks(
    chunks: Sequence[Chunk],
    dense: Sequence[list[float]],
    sparse: Sequence[SparseVector],
    collection: str = QDRANT_COLLECTION,
) -> int:
    if not chunks:
        return 0
    if not (len(chunks) == len(dense) == len(sparse)):
        raise ValueError("chunks, dense and sparse must be the same length")

    client = get_client()
    points = [_to_point(c, d, s) for c, d, s in zip(chunks, dense, sparse)]
    for batch in batched(points, UPSERT_BATCH):
        await client.upsert(collection_name=collection, points=batch, wait=True)
    return len(points)


async def index_chunks(
    chunks: Sequence[Chunk],
    collection: str = QDRANT_COLLECTION,
    on_batch=None,
) -> int:
    indexed = 0
    for batch in batched(list(chunks), UPSERT_BATCH):
        dense, sparse = await embed([c.text for c in batch])
        indexed += await upsert_chunks(batch, dense, sparse, collection)
        if on_batch is not None:
            on_batch(indexed)
    return indexed


async def delete_document(
    user_id: str, document_id: str, collection: str = QDRANT_COLLECTION
) -> None:
    await get_client().delete(
        collection_name=collection,
        points_selector=models.FilterSelector(
            filter=tenant_filter(user_id, [document_id])
        ),
        wait=True,
    )


async def count(
    user_id: str | None = None,
    document_id: str | None = None,
    collection: str = QDRANT_COLLECTION,
) -> int:
    query_filter = (
        tenant_filter(user_id, [document_id] if document_id else None)
        if user_id
        else None
    )
    result = await get_client().count(
        collection_name=collection, count_filter=query_filter, exact=True
    )
    return result.count


async def search(
    query: str,
    user_id: str,
    limit: int = 6,
    document_ids: Sequence[str] | None = None,
    collection: str = QDRANT_COLLECTION,
) -> list[dict[str, Any]]:
    dense, sparse = await embed([query])
    query_filter = tenant_filter(user_id, document_ids)
    candidates = max(limit * 4, 20)

    result = await get_client().query_points(
        collection_name=collection,
        prefetch=[
            models.Prefetch(
                query=dense[0], using=DENSE, limit=candidates, filter=query_filter
            ),
            models.Prefetch(
                query=models.SparseVector(
                    indices=sparse[0].indices, values=sparse[0].values
                ),
                using=SPARSE,
                limit=candidates,
                filter=query_filter,
            ),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        query_filter=query_filter,
        limit=limit,
        with_payload=True,
    )

    return [
        {"id": str(p.id), "score": p.score, **(p.payload or {})} for p in result.points
    ]