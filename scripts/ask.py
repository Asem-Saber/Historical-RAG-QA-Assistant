import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select 

from src.agent.rag import answer  
from src.core.config import TOP_K 
from src.db.models import User  
from src.db.session import session_scope  


async def resolve_user(email: str) -> str | None:
    async with session_scope() as session:
        found = await session.execute(select(User).where(User.email == email))
        user = found.scalar_one_or_none()
        return user.id if user else None


async def run(args: argparse.Namespace) -> int:
    user_id = await resolve_user(args.user_email)
    if user_id is None:
        print(f"no such user: {args.user_email}", file=sys.stderr)
        return 1

    result = await answer(
        args.question,
        user_id=user_id,
        top_k=args.top_k,
        document_ids=args.document_ids or None,
    )

    print(result.text)
    print()
    if not result.sources:
        return 0

    cited = set(result.cited)
    print("sources")
    for source in result.sources:
        mark = "*" if source.number in cited else " "
        where = ", ".join(str(p) for p in source.pages) or "?"
        section = " > ".join(source.heading_path) or "-"
        print(f" {mark}[{source.number}] {source.filename} p{where} ({source.score:.3f})")
        print(f"      {section}")

    usage = result.usage or {}
    print()
    print(
        f"model {result.model} | {usage.get('total_tokens', '?')} tokens"
        f" | ${float(usage.get('cost') or 0):.5f}"
        f" | {len(cited)}/{len(result.sources)} sources cited"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask a question over your documents")
    parser.add_argument("question")
    parser.add_argument("--user-email", default="dev@quire.local")
    parser.add_argument("--top-k", type=int, default=TOP_K)
    parser.add_argument("--document-ids", nargs="*", default=None)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())