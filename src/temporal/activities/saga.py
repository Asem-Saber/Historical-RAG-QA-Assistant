import logging

from temporalio import activity

from src.db import documents, qdrant, storage
from src.db.models import DocumentStatus
from src.db.session import session_scope
from src.temporal.shared import SagaParams

log = logging.getLogger(__name__)


@activity.defn
async def cleanup_failed(params: SagaParams) -> None:
    try:
        await qdrant.delete_document(params.user_id, params.document_id)
    except Exception:
        log.warning("qdrant cleanup failed for %s", params.document_id, exc_info=True)

    try:
        removed = await storage.delete_prefix(
            storage.document_prefix(params.user_id, params.document_id)
        )
        log.info("removed %d objects for %s", removed, params.document_id)
    except Exception:
        log.warning("storage cleanup failed for %s", params.document_id, exc_info=True)

    async with session_scope() as session:
        await documents.set_status(
            session,
            params.document_id,
            DocumentStatus.FAILED,
            error_message=params.error[:1000],
        )
