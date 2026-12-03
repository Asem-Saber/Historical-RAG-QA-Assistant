import asyncio
import logging

from temporalio.worker import Worker

from src.core.config import (
    MAX_CONCURRENT_ACTIVITIES,
    MAX_CONCURRENT_WORKFLOW_TASKS,
    TEMPORAL_ADDRESS,
    TEMPORAL_TASK_QUEUE,
    setup_logging,
)
from src.db import qdrant, storage
from src.db.embeddings import warm_sparse_model
from src.ingestion.converter import warm_converters
from src.temporal import activities, workflows
from src.temporal.client import get_client

log = logging.getLogger(__name__)


async def warm_up() -> None:
    log.info("loading docling models")
    await asyncio.to_thread(warm_converters)
    await asyncio.to_thread(warm_sparse_model)
    await storage.ensure_bucket()
    await qdrant.ensure_collection()
    log.info("warm")


async def main() -> None:
    setup_logging(console=True)
    await warm_up()

    client = await get_client()
    worker = Worker(
        client,
        task_queue=TEMPORAL_TASK_QUEUE,
        workflows=workflows.ALL,
        activities=activities.ALL,
        max_concurrent_activities=MAX_CONCURRENT_ACTIVITIES,
        max_concurrent_workflow_tasks=MAX_CONCURRENT_WORKFLOW_TASKS,
    )

    log.info("worker ready on %s queue=%s", TEMPORAL_ADDRESS, TEMPORAL_TASK_QUEUE)
    await worker.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
