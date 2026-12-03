from temporalio import activity

from src.db import documents
from src.db.models import DocumentStatus
from src.db.session import session_scope
from src.temporal.shared import StatusParams


@activity.defn
async def update_status(params: StatusParams) -> None:
    fields: dict = {}
    if params.chunk_count is not None:
        fields["chunk_count"] = params.chunk_count
    if params.error_message is not None:
        fields["error_message"] = params.error_message

    async with session_scope() as session:
        await documents.set_status(
            session, params.document_id, DocumentStatus(params.status), **fields
        )
