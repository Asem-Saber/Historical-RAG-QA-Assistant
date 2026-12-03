from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

from src.temporal.shared import (
    ChunkParams,
    IndexParams,
    IngestParams,
    IngestResult,
    ParseParams,
    SagaParams,
    StatusParams,
)

from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from src.db.models import DocumentStatus
    from src.temporal.activities import (
        chunk_document,
        cleanup_failed,
        embed_and_index,
        parse_document,
        update_status,
    )

STATUS_TIMEOUT = timedelta(seconds=30)
PARSE_TIMEOUT = timedelta(minutes=60)
SAGA_TIMEOUT = timedelta(minutes=2)

RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=60),
    maximum_attempts=5,
    non_retryable_error_types=["UnsupportedDocument"],
)


def describe_failure(exc: BaseException) -> str:
    inner: BaseException = exc
    while inner.__cause__ is not None:
        inner = inner.__cause__
    if isinstance(inner, ApplicationError):
        return f"{inner.type or type(inner).__name__}: {inner.message}"
    return f"{type(inner).__name__}: {inner}"


@workflow.defn
class DocumentIngestionWorkflow:
    @workflow.run
    async def run(self, params: IngestParams) -> IngestResult:
        try:
            await self._status(params.document_id, DocumentStatus.PARSING)
            parsed = await workflow.execute_activity(
                parse_document,
                ParseParams(
                    document_id=params.document_id,
                    user_id=params.user_id,
                    storage_uri=params.storage_uri,
                    filename=params.filename,
                    rtl=params.rtl,
                    fix_digits=params.fix_digits,
                    describe_pictures=params.describe_pictures,
                ),
                start_to_close_timeout=PARSE_TIMEOUT,
                heartbeat_timeout=timedelta(seconds=60),
                retry_policy=RETRY,
            )

            await self._status(params.document_id, DocumentStatus.CHUNKING)
            chunked = await workflow.execute_activity(
                chunk_document,
                ChunkParams(
                    document_id=params.document_id,
                    user_id=params.user_id,
                    parsed_uri=parsed.parsed_uri,
                ),
                start_to_close_timeout=timedelta(minutes=5),
                retry_policy=RETRY,
            )

            await self._status(
                params.document_id,
                DocumentStatus.INDEXING,
                chunk_count=chunked.n_chunks,
            )
            indexed = await workflow.execute_activity(
                embed_and_index,
                IndexParams(
                    document_id=params.document_id,
                    user_id=params.user_id,
                    chunks_uri=chunked.chunks_uri,
                ),
                start_to_close_timeout=timedelta(minutes=25),
                heartbeat_timeout=timedelta(seconds=60),
                retry_policy=RETRY,
            )

            await self._status(params.document_id, DocumentStatus.READY)
            return IngestResult(
                document_id=params.document_id,
                status=DocumentStatus.READY.value,
                n_pages=parsed.n_pages,
                n_chunks=chunked.n_chunks,
                indexed=indexed.indexed,
            )

        except Exception as exc:
            await workflow.execute_activity(
                cleanup_failed,
                SagaParams(
                    document_id=params.document_id,
                    user_id=params.user_id,
                    error=describe_failure(exc),
                ),
                start_to_close_timeout=SAGA_TIMEOUT,
            )
            raise

    async def _status(self, document_id: str, status, **fields) -> None:
        await workflow.execute_activity(
            update_status,
            StatusParams(document_id=document_id, status=status.value, **fields),
            start_to_close_timeout=STATUS_TIMEOUT,
            retry_policy=RETRY,
        )
