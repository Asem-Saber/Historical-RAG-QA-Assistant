from temporalio import activity

from src.db import qdrant, storage
from src.ingestion.elements import Chunk
from src.temporal.shared import IndexParams, IndexResult


@activity.defn
async def embed_and_index(params: IndexParams) -> IndexResult:
    chunks = [Chunk.from_dict(d) for d in await storage.get_json(params.chunks_uri)]
    activity.heartbeat(0)
    indexed = await qdrant.index_chunks(chunks, on_batch=activity.heartbeat)
    return IndexResult(indexed=indexed)
