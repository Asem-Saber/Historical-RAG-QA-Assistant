import asyncio
from dataclasses import asdict

from temporalio import activity

from src.core.config import HEARTBEAT_SECONDS
from src.db import storage
from src.ingestion.parser import parse
from src.temporal.shared import ParseParams, ParseResult


@activity.defn
async def parse_document(params: ParseParams) -> ParseResult:
    data = await storage.get_bytes(params.storage_uri)
    activity.heartbeat("downloaded")

    def store_image(index: int, png: bytes) -> str:
        return storage.put_bytes_sync(
            storage.image_key(params.user_id, params.document_id, index),
            png,
            content_type="image/png",
        )

    task = asyncio.create_task(
        asyncio.to_thread(
            parse,
            data,
            source=params.filename,
            document_id=params.document_id,
            user_id=params.user_id,
            on_image=store_image,
            rtl=params.rtl,
            fix_digits=params.fix_digits,
            describe_pictures=params.describe_pictures,
        )
    )
    while True:
        done, _ = await asyncio.wait({task}, timeout=HEARTBEAT_SECONDS)
        if done:
            break
        activity.heartbeat("parsing")

    parsed = await task
    activity.heartbeat("parsed")

    parsed_uri = await storage.put_json(
        storage.parsed_key(params.user_id, params.document_id), asdict(parsed)
    )
    return ParseResult(
        parsed_uri=parsed_uri,
        n_pages=parsed.n_pages,
        n_elements=len(parsed.elements),
        rtl=parsed.rtl,
    )