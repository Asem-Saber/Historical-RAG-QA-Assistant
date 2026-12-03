import argparse
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select 

from src.core.config import PROJECT_ROOT, TEMPORAL_TASK_QUEUE
from src.db import documents, qdrant, storage 
from src.db.models import User  
from src.db.session import session_scope  
from src.ingestion.parser import UnsupportedDocument, content_hash, validate  
from src.temporal.client import get_client  
from src.temporal.shared import IngestParams, workflow_id  
from src.temporal.workflows import DocumentIngestionWorkflow 


async def ensure_user(email: str) -> str:
    async with session_scope() as session:
        found = await session.execute(select(User).where(User.email == email))
        user = found.scalar_one_or_none()
        if user is None:
            user = User(email=email, hashed_password="dev-only")
            session.add(user)
            await session.flush()
        return user.id


async def run(args: argparse.Namespace) -> int:
    path = args.path if args.path.is_absolute() else PROJECT_ROOT / args.path
    if not path.exists():
        print(f"not found: {path}", file=sys.stderr)
        return 1

    data = path.read_bytes()
    digest = content_hash(data)

    try:
        pages, detected_rtl = validate(data, path.name)
    except UnsupportedDocument as exc:
        print(f"rejected: {exc}", file=sys.stderr)
        return 1

    user_id = await ensure_user(args.user_email)
    document_id = uuid.uuid4().hex

    async with session_scope() as session:
        if args.force:
            previous = await documents.get_by_hash(session, user_id, digest)
            if previous is not None:
                await qdrant.delete_document(user_id, previous.id)
                await storage.delete_prefix(storage.document_prefix(user_id, previous.id))
                await session.delete(previous)
                print(f"force   : removed previous document {previous.id}")

        claim = await documents.claim(
            session,
            user_id=user_id,
            content_hash=digest,
            filename=path.name,
            storage_uri=storage.to_uri(storage.raw_key(user_id, document_id)),
            file_size=len(data),
            mime_type="application/pdf",
            document_id=document_id,
        )
        document_id = claim.document.id
        should_ingest = claim.ingest
        status = claim.document.status
        chunk_count = claim.document.chunk_count

    print(f"file    : {path.name} ({len(data) / 1e6:.1f} MB, {pages} pages, rtl={detected_rtl})")
    print(f"user    : {args.user_email} -> {user_id}")
    print(f"document: {document_id} status={status}")

    if not should_ingest:
        print(f"\nalready ingested: {chunk_count} chunks. Use --force to redo it.")
        return 0

    await storage.ensure_bucket()
    storage_uri = await storage.put_bytes(
        storage.raw_key(user_id, document_id), data, content_type="application/pdf"
    )
    print(f"upload  : {storage_uri}")

    client = await get_client()
    handle = await client.start_workflow(
        DocumentIngestionWorkflow.run,
        IngestParams(
            document_id=document_id,
            user_id=user_id,
            storage_uri=storage_uri,
            filename=path.name,
            rtl=detected_rtl,
            fix_digits=args.fix_digits,
            describe_pictures=args.pictures,
        ),
        id=workflow_id(document_id),
        task_queue=TEMPORAL_TASK_QUEUE,
    )

    print(f"workflow: {handle.id} (run {handle.result_run_id})")
    print(f"watch   : http://localhost:8080/namespaces/default/workflows/{handle.id}")

    if not args.wait:
        return 0

    print("\nwaiting...")
    try:
        result = await handle.result()
    except Exception as exc:
        print(f"\nworkflow failed: {exc}", file=sys.stderr)
        return 1

    print(f"\n{result.status}: {result.n_pages} pages -> {result.n_chunks} chunks -> {result.indexed} points")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload a PDF and start its ingestion workflow")
    parser.add_argument("path", type=Path)
    parser.add_argument("--user-email", default="dev@quire.local")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--wait", action="store_true", help="block until the workflow finishes")
    parser.add_argument("--fix-digits", action="store_true")
    parser.add_argument("--no-pictures", dest="pictures", action="store_false", default=None)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
