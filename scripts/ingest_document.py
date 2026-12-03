import argparse
import asyncio
import sys
import time
import uuid
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select 

from src.core.config import PROJECT_ROOT  
from src.db import documents, qdrant, storage  
from src.db.models import DocumentStatus, User
from src.db.session import session_scope  
from src.ingestion.chunker import MarkdownChunker  
from src.ingestion.elements import ParsedDoc  
from src.ingestion.parser import UnsupportedDocument, content_hash, parse, validate  


def log(step: str, message: str) -> None:
    print(f"  {step:<10} {message}", flush=True)


async def ensure_user(email: str) -> str:
    async with session_scope() as session:
        found = await session.execute(select(User).where(User.email == email))
        user = found.scalar_one_or_none()
        if user is None:
            user = User(email=email, hashed_password="dev-only")
            session.add(user)
            await session.flush()
        return user.id


async def set_status(document_id: str, status: DocumentStatus, **fields) -> None:
    async with session_scope() as session:
        await documents.set_status(session, document_id, status, **fields)


async def saga(user_id: str, document_id: str, error: str) -> None:
    log("saga", f"compensating: {error[:90]}")
    try:
        await qdrant.delete_document(user_id, document_id)
    except Exception as exc:
        log("saga", f"qdrant cleanup failed: {exc}")
    try:
        removed = await storage.delete_prefix(storage.document_prefix(user_id, document_id))
        log("saga", f"deleted {removed} objects")
    except Exception as exc:
        log("saga", f"storage cleanup failed: {exc}")
    await set_status(document_id, DocumentStatus.FAILED, error_message=error[:1000])


async def run(args: argparse.Namespace) -> int:
    path = args.path if args.path.is_absolute() else PROJECT_ROOT / args.path
    if not path.exists():
        print(f"not found: {path}", file=sys.stderr)
        return 1

    data = path.read_bytes()
    digest = content_hash(data)
    print(f"file   : {path.name} ({len(data) / 1e6:.1f} MB)")
    print(f"sha256 : {digest[:16]}...")

    try:
        pages, rtl = validate(data, path.name)
    except UnsupportedDocument as exc:
        print(f"rejected: {exc}", file=sys.stderr)
        return 1
    print(f"pages  : {pages} | rtl: {rtl}")

    await storage.ensure_bucket()
    await qdrant.ensure_collection()
    user_id = await ensure_user(args.user_email)
    print(f"user   : {args.user_email} -> {user_id}")
    print()

    document_id = uuid.uuid4().hex
    async with session_scope() as session:
        if args.force:
            existing = await documents.get_by_hash(session, user_id, digest)
            if existing is not None:
                await qdrant.delete_document(user_id, existing.id)
                await storage.delete_prefix(storage.document_prefix(user_id, existing.id))
                await session.delete(existing)
                log("force", f"removed previous document {existing.id}")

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

    log("claim", f"{document_id} status={status} ingest={should_ingest}")
    if not should_ingest:
        print()
        print(f"already ingested: {chunk_count} chunks. Re-run with --force to redo it.")
        return 0

    started = time.perf_counter()
    try:
        raw_uri = await storage.put_bytes(
            storage.raw_key(user_id, document_id), data, content_type="application/pdf"
        )
        log("upload", raw_uri)

        await set_status(document_id, DocumentStatus.PARSING)
        mark = time.perf_counter()
        parsed = parse(
            await storage.get_bytes(raw_uri),
            source=path.name,
            document_id=document_id,
            user_id=user_id,
            on_image=lambda index, png: storage.put_bytes_sync(
                storage.image_key(user_id, document_id, index), png, content_type="image/png"
            ),
            rtl=rtl,
            fix_digits=args.fix_digits,
            describe_pictures=args.pictures,
        )
        await storage.put_json(storage.parsed_key(user_id, document_id), asdict(parsed))
        log("parse", f"{len(parsed.elements)} elements in {time.perf_counter() - mark:.1f}s")

        await set_status(document_id, DocumentStatus.CHUNKING)
        mark = time.perf_counter()
        reloaded = ParsedDoc.from_dict(
            await storage.get_json(storage.to_uri(storage.parsed_key(user_id, document_id)))
        )
        chunks = MarkdownChunker().chunk(reloaded)
        await storage.put_json(
            storage.chunks_key(user_id, document_id), [c.to_dict() for c in chunks]
        )
        log("chunk", f"{len(chunks)} chunks in {time.perf_counter() - mark:.1f}s")

        await set_status(document_id, DocumentStatus.INDEXING, chunk_count=len(chunks))
        mark = time.perf_counter()
        indexed = await qdrant.index_chunks(chunks)
        log("index", f"{indexed} points in {time.perf_counter() - mark:.1f}s")

        await set_status(document_id, DocumentStatus.READY)
    except Exception as exc:
        await saga(user_id, document_id, f"{type(exc).__name__}: {exc}")
        print()
        print(f"FAILED after {time.perf_counter() - started:.1f}s", file=sys.stderr)
        raise

    print()
    print(f"READY in {time.perf_counter() - started:.1f}s")
    print(f"  document_id : {document_id}")
    print(f"  user_id     : {user_id}")
    print(f"  qdrant      : {await qdrant.count(user_id, document_id)} points")
    print(f"  objects     : {len(await storage.list_keys(storage.document_prefix(user_id, document_id)))}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the whole ingestion pipeline on one PDF")
    parser.add_argument("path", type=Path)
    parser.add_argument("--user-email", default="dev@quire.local")
    parser.add_argument("--force", action="store_true", help="re-ingest even if seen before")
    parser.add_argument("--fix-digits", action="store_true")
    parser.add_argument("--no-pictures", dest="pictures", action="store_false", default=None)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
