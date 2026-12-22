import asyncio
import hashlib
import logging
import mimetypes
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from temporalio.client import WorkflowExecutionStatus
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from src.api.dependencies import CurrentUser, SessionDep, by_user
from src.api.sse import HEADERS, HEARTBEAT, event
from src.core.config import (
    API_MAX_PAGE_SIZE,
    API_PAGE_SIZE,
    EVENTS_HEARTBEAT_SECONDS,
    EVENTS_POLL_SECONDS,
    MAX_UPLOAD_BYTES,
    TEMPORAL_TASK_QUEUE,
)
from src.core.schemas import (
    ChunkPage,
    ChunkResponse,
    DocumentEvent,
    DocumentResponse,
    ReingestRequest,
    UploadResponse,
    public_status,
)
from src.db import documents as repo
from src.db import qdrant, storage
from src.db.models import Document
from src.db.session import session_scope
from src.ingestion.parser import PDF_MIME, UnsupportedDocument, validate
from src.temporal.client import get_shared_client
from src.temporal.shared import IngestParams, workflow_id
from src.temporal.workflows import DocumentIngestionWorkflow

log = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

READ_CHUNK = 1 << 20

async def still_running(client, document_id: str) -> bool:
    try:
        described = await client.get_workflow_handle(
            workflow_id(document_id)
        ).describe()
    except RPCError as exc:
        if exc.status is RPCStatusCode.NOT_FOUND:
            return False
        raise
    return described.status == WorkflowExecutionStatus.RUNNING


async def read_upload(upload: UploadFile) -> tuple[bytes, str]:
    digest = hashlib.sha256()
    parts: list[bytes] = []
    total = 0

    while chunk := await upload.read(READ_CHUNK):
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                f"file is over the {MAX_UPLOAD_BYTES / 1e6:.0f} MB limit",
            )
        digest.update(chunk)
        parts.append(chunk)

    if total == 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "file is empty")
    return b"".join(parts), digest.hexdigest()


@router.post(
    "",
    response_model=UploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(by_user("upload"))],
)
async def upload_document(
    user: CurrentUser,
    session: SessionDep,
    response: Response,
    file: UploadFile,
) -> UploadResponse:
    data, content_hash = await read_upload(file)

    try:
        validate(data, file.filename or "upload.pdf")
    except UnsupportedDocument as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc

    document_id = uuid.uuid4().hex
    claim = await repo.claim(
        session,
        user_id=user.id,
        content_hash=content_hash,
        filename=file.filename or "upload.pdf",
        storage_uri=storage.to_uri(storage.raw_key(user.id, document_id)),
        file_size=len(data),
        mime_type=PDF_MIME,
        document_id=document_id,
    )
    document = claim.document

    if not claim.ingest:
        response.status_code = status.HTTP_200_OK
        return UploadResponse(
            document=DocumentResponse.model_validate(document), ingesting=False
        )

    await storage.put_bytes(
        storage.raw_key(user.id, document.id), data, content_type=PDF_MIME
    )
    await session.commit()

    client = await get_shared_client()
    handle = await client.start_workflow(
        DocumentIngestionWorkflow.run,
        IngestParams(
            document_id=document.id,
            user_id=user.id,
            storage_uri=document.storage_uri,
            filename=document.filename,
        ),
        id=workflow_id(document.id),
        task_queue=TEMPORAL_TASK_QUEUE,
    )

    return UploadResponse(
        document=DocumentResponse.model_validate(document),
        ingesting=True,
        workflow_id=handle.id,
    )


@router.get(
    "",
    response_model=list[DocumentResponse],
    dependencies=[Depends(by_user("general"))],
)
async def list_documents(
    user: CurrentUser,
    session: SessionDep,
    limit: int = Query(API_PAGE_SIZE, ge=1, le=API_MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
) -> list[Document]:
    found = await session.execute(
        select(Document)
        .where(Document.user_id == user.id)
        .order_by(Document.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(found.scalars().all())


async def status_rows(user_id: str) -> dict[str, tuple[str, int, str | None]]:
    async with session_scope() as session:
        found = await session.execute(
            select(
                Document.id,
                Document.status,
                Document.chunk_count,
                Document.error_message,
            ).where(Document.user_id == user_id)
        )
        return {
            row.id: (public_status(row.status), row.chunk_count, row.error_message)
            for row in found
        }


async def document_event_stream(user_id: str) -> AsyncIterator[str]:
    seen: dict[str, tuple[str, int, str | None]] = {}
    last_sent = time.monotonic()

    while True:
        current = await status_rows(user_id)

        for document_id, state in current.items():
            if seen.get(document_id) == state:
                continue
            status_value, chunk_count, error_message = state
            yield event(
                "status",
                DocumentEvent(
                    document_id=document_id,
                    status=status_value,
                    chunk_count=chunk_count,
                    error_message=error_message,
                ).model_dump(),
            )
            last_sent = time.monotonic()

        for document_id in seen.keys() - current.keys():
            yield event("deleted", {"document_id": document_id})
            last_sent = time.monotonic()

        seen = current

        if time.monotonic() - last_sent >= EVENTS_HEARTBEAT_SECONDS:
            yield HEARTBEAT
            last_sent = time.monotonic()

        await asyncio.sleep(EVENTS_POLL_SECONDS)


@router.get("/events")
async def document_events(user: CurrentUser) -> StreamingResponse:
    return StreamingResponse(
        document_event_stream(user.id),
        media_type="text/event-stream",
        headers=HEADERS,
    )


def asset_key(user_id: str, document_id: str, key: str) -> str:
    parts = [part for part in key.replace("\\", "/").split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid asset key")
    return storage.document_prefix(user_id, document_id) + "/".join(parts)


@router.get("/{document_id}/assets/{key:path}")
async def get_asset(
    document_id: str, key: str, user: CurrentUser, session: SessionDep
) -> Response:
    document = await session.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")

    full_key = asset_key(user.id, document_id, key)
    try:
        data = await storage.get_bytes(storage.to_uri(full_key))
    except storage.ObjectNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "asset not found") from exc

    return Response(
        data,
        media_type=mimetypes.guess_type(full_key)[0] or "application/octet-stream",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post(
    "/{document_id}/reingest",
    response_model=UploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(by_user("upload"))],
)
async def reingest_document(
    document_id: str,
    user: CurrentUser,
    session: SessionDep,
    options: ReingestRequest | None = None,
) -> UploadResponse:
    document = await session.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")

    try:
        client = await get_shared_client()
        running = await still_running(client, document_id)
    except Exception as exc:
        log.exception("could not reach temporal for %s", document_id)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "ingestion could not be queued, try again shortly",
        ) from exc

    if running:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "this document is already being ingested"
        )

    if not await storage.exists(document.storage_uri):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "the original file is no longer stored, upload it again",
        )

    wanted = options or ReingestRequest()

    await qdrant.delete_document(user.id, document_id)
    await storage.delete_derived(user.id, document_id)
    await repo.reset_for_retry(session, document)
    await session.commit()

    try:
        handle = await client.start_workflow(
            DocumentIngestionWorkflow.run,
            IngestParams(
                document_id=document.id,
                user_id=user.id,
                storage_uri=document.storage_uri,
                filename=document.filename,
                rtl=wanted.rtl,
                fix_digits=wanted.fix_digits,
                describe_pictures=wanted.describe_pictures,
            ),
            id=workflow_id(document.id),
            task_queue=TEMPORAL_TASK_QUEUE,
        )
    except WorkflowAlreadyStartedError as exc:
        await repo.mark_failed(session, document, "a previous ingestion is still running")
        await session.commit()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "this document is already being ingested"
        ) from exc
    except Exception as exc:
        log.exception("could not start re-ingestion for %s", document_id)
        await repo.mark_failed(session, document, f"could not be queued: {exc}")
        await session.commit()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "ingestion could not be queued, try again shortly",
        ) from exc

    return UploadResponse(
        document=DocumentResponse.model_validate(document),
        ingesting=True,
        workflow_id=handle.id,
    )


@router.get(
    "/{document_id}/chunks",
    response_model=ChunkPage,
    dependencies=[Depends(by_user("general"))],
)
async def list_chunks(
    document_id: str,
    user: CurrentUser,
    session: SessionDep,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ChunkPage:
    document = await session.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")

    try:
        stored = await storage.get_json(
            storage.to_uri(storage.chunks_key(user.id, document_id))
        )
    except storage.ObjectNotFound:
        return ChunkPage(total=0, chunks=[])

    window = stored[offset : offset + limit]
    return ChunkPage(
        total=len(stored),
        chunks=[
            ChunkResponse(
                index=chunk.get("index", position + offset),
                kind=chunk.get("kind", "text"),
                text=chunk.get("text", ""),
                heading_path=chunk.get("heading_path", []),
                pages=chunk.get("pages", []),
                n_tokens=chunk.get("n_tokens", 0),
            )
            for position, chunk in enumerate(window)
        ],
    )


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    dependencies=[Depends(by_user("general"))],
)
async def get_document(
    document_id: str, user: CurrentUser, session: SessionDep
) -> Document:
    document = await session.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return document


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(by_user("general"))],
)
async def delete_document(
    document_id: str, user: CurrentUser, session: SessionDep
) -> None:
    document = await session.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")

    await qdrant.delete_document(user.id, document_id)
    await storage.delete_prefix(storage.document_prefix(user.id, document_id))
    await session.delete(document)