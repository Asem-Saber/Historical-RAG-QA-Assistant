from temporalio import activity

from src.db import storage
from src.ingestion.chunker import MarkdownChunker
from src.ingestion.elements import ParsedDoc
from src.temporal.shared import ChunkParams, ChunkResult


@activity.defn
async def chunk_document(params: ChunkParams) -> ChunkResult:
    parsed = ParsedDoc.from_dict(await storage.get_json(params.parsed_uri))
    chunks = MarkdownChunker().chunk(parsed)

    chunks_uri = await storage.put_json(
        storage.chunks_key(params.user_id, params.document_id),
        [chunk.to_dict() for chunk in chunks],
    )
    return ChunkResult(chunks_uri=chunks_uri, n_chunks=len(chunks))
