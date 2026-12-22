from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Document, DocumentStatus

IN_FLIGHT = frozenset(
    {
        DocumentStatus.PENDING,
        DocumentStatus.PARSING,
        DocumentStatus.CHUNKING,
        DocumentStatus.INDEXING,
    }
)


@dataclass(slots=True)
class Claim:
    document: Document
    ingest: bool


async def get_by_hash(
    session: AsyncSession, user_id: str, content_hash: str
) -> Document | None:
    result = await session.execute(
        select(Document).where(
            Document.user_id == user_id, Document.content_hash == content_hash
        )
    )
    return result.scalar_one_or_none()


async def reset_for_retry(session: AsyncSession, document: Document) -> Document:
    document.status = DocumentStatus.PENDING.value
    document.error_message = None
    document.chunk_count = 0
    await session.flush()
    return document


async def mark_failed(session: AsyncSession, document: Document, error: str) -> Document:
    document.status = DocumentStatus.FAILED.value
    document.error_message = error[:1000]
    await session.flush()
    return document


async def claim(
    session: AsyncSession,
    user_id: str,
    content_hash: str,
    filename: str,
    storage_uri: str,
    file_size: int,
    mime_type: str,
    document_id: str | None = None,
) -> Claim:
    existing = await get_by_hash(session, user_id, content_hash)
    if existing is not None:
        if existing.status == DocumentStatus.FAILED:
            return Claim(await reset_for_retry(session, existing), ingest=True)
        return Claim(existing, ingest=False)

    document = Document(
        user_id=user_id,
        content_hash=content_hash,
        filename=filename,
        storage_uri=storage_uri,
        file_size=file_size,
        mime_type=mime_type,
        status=DocumentStatus.PENDING.value,
    )
    if document_id:
        document.id = document_id

    try:
        async with session.begin_nested():
            session.add(document)
            await session.flush()
    except IntegrityError:
        winner = await get_by_hash(session, user_id, content_hash)
        if winner is None:
            raise
        return Claim(winner, ingest=False)

    return Claim(document, ingest=True)


async def set_status(
    session: AsyncSession,
    document_id: str,
    status: DocumentStatus,
    **fields,
) -> None:
    if status is DocumentStatus.READY:
        fields.setdefault("indexed_at", datetime.now(UTC))
    await session.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(status=status.value, **fields)
    )


async def get(session: AsyncSession, document_id: str) -> Document | None:
    return await session.get(Document, document_id)