import hashlib
import logging
import uuid

from fastapi import APIRouter, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select

from src.api.dependencies import CurrentUser, SessionDep
from src.core.config import (
    API_MAX_PAGE_SIZE,
    API_PAGE_SIZE,
    MAX_UPLOAD_BYTES,
    TEMPORAL_TASK_QUEUE,
)
from src.core.schemas import DocumentResponse, UploadResponse
from src.db import documents as repo
from src.db import qdrant, storage
from src.db.models import Document
from src.ingestion.parser import PDF_MIME, UnsupportedDocument, validate
from src.temporal.client import get_shared_client
from src.temporal.shared import IngestParams, workflow_id
from src.temporal.workflows import DocumentIngestionWorkflow

log = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

READ_CHUNK = 1 << 20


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


@router.post("", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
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


@router.get("", response_model=list[DocumentResponse])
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


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: str, user: CurrentUser, session: SessionDep
) -> Document:
    document = await session.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str, user: CurrentUser, session: SessionDep
) -> None:
    document = await session.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")

    await qdrant.delete_document(user.id, document_id)
    await storage.delete_prefix(storage.document_prefix(user.id, document_id))
    await session.delete(document)