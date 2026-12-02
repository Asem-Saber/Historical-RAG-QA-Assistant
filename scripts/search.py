import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  

from src.db import qdrant  
from src.db.models import Document, User 
from src.db.session import session_scope  


async def resolve_user(email: str) -> str | None:
    async with session_scope() as session:
        found = await session.execute(select(User).where(User.email == email))
        user = found.scalar_one_or_none()
        return user.id if user else None


async def list_documents(user_id: str) -> None:
    async with session_scope() as session:
        found = await session.execute(
            select(Document).where(Document.user_id == user_id).order_by(Document.created_at)
        )
        rows = found.scalars().all()

    if not rows:
        print("no documents for this user")
        return
    print(f"{'document_id':<34}{'status':<10}{'chunks':>7}  filename")
    for row in rows:
        print(f"{row.id:<34}{row.status:<10}{row.chunk_count:>7}  {row.filename}")


async def run(args: argparse.Namespace) -> int:
    user_id = await resolve_user(args.user_email)
    if user_id is None:
        print(f"no such user: {args.user_email}", file=sys.stderr)
        return 1

    if args.list:
        await list_documents(user_id)
        return 0

    if not args.query:
        print("give a query, or use --list", file=sys.stderr)
        return 1

    total = await qdrant.count(user_id)
    print(f"user {args.user_email} has {total} indexed chunks")
    print()

    hits = await qdrant.search(
        args.query,
        user_id=user_id,
        limit=args.limit,
        document_ids=args.document_ids or None,
    )
    if not hits:
        print("no hits")
        return 0

    for rank, hit in enumerate(hits, start=1):
        path = " > ".join(hit.get("heading_path") or []) or "-"
        body = (hit.get("content") or "").replace("\n", " ")
        print(f"{rank}. score={hit['score']:.4f}  {hit['content_type']}  pages={hit.get('pages')}")
        print(f"   section : {path}")
        print(f"   document: {hit['document_id']}")
        print(f"   {body[:args.width]}")
        print()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Hybrid search over one user's chunks")
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--user-email", default="dev@quire.local")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--document-ids", nargs="*", default=None)
    parser.add_argument("--width", type=int, default=240)
    parser.add_argument("--list", action="store_true", help="list this user's documents")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
