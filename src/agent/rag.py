import logging
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

from sqlalchemy import select

from src.agent import prompts
from src.agent.llm import Completion, complete
from src.core import tracing
from src.core.config import CONTEXT_TOKENS, MIN_SCORE, TOP_K
from src.db import qdrant, storage
from src.db.models import Document
from src.db.session import session_scope
from src.ingestion.chunker import count_tokens

log = logging.getLogger(__name__)

CITATION = re.compile(r"\[(\d+)\]")


def cited(text: str) -> list[int]:
    return sorted({int(n) for n in CITATION.findall(text)})


@dataclass(slots=True)
class Source:
    number: int
    chunk_id: str
    document_id: str
    filename: str
    content_type: str
    pages: list[int] = field(default_factory=list)
    heading_path: list[str] = field(default_factory=list)
    score: float = 0.0
    image_path: str | None = None
    content: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Answer:
    question: str
    text: str
    sources: list[Source] = field(default_factory=list)
    model: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    grounded: bool = True

    @property
    def cited(self) -> list[int]:
        return cited(self.text)

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answer": self.text,
            "grounded": self.grounded,
            "model": self.model,
            "usage": self.usage,
            "sources": [s.to_dict() for s in self.sources],
        }


async def _filenames(document_ids: Sequence[str]) -> dict[str, str]:
    if not document_ids:
        return {}
    async with session_scope() as session:
        found = await session.execute(
            select(Document.id, Document.filename).where(Document.id.in_(set(document_ids)))
        )
        return {row.id: row.filename for row in found}


def _asset_path(uri: str | None, user_id: str, document_id: str) -> str | None:
    if not uri:
        return None
    try:
        _, key = storage.from_uri(uri)
    except storage.StorageError:
        return None
    prefix = storage.document_prefix(user_id, document_id)
    return key[len(prefix) :] if key.startswith(prefix) else None


def _traced(source: "Source") -> dict[str, Any]:
    return {
        "number": source.number,
        "filename": source.filename,
        "pages": source.pages,
        "score": round(source.score, 4),
        "content": source.content,
    }


def _fit_to_budget(hits: list[dict], budget: int) -> list[dict]:
    kept: list[dict] = []
    used = 0
    for hit in hits:
        cost = count_tokens(hit.get("content") or "")
        if kept and used + cost > budget:
            break
        kept.append(hit)
        used += cost
    return kept


async def retrieve(
    question: str,
    user_id: str,
    top_k: int = TOP_K,
    document_ids: Sequence[str] | None = None,
    min_score: float = MIN_SCORE,
) -> list[Source]:
    with tracing.span("retrieve") as span:
        tracing.record(
            span,
            input=question,
            metadata={
                "top_k": top_k,
                "min_score": min_score,
                "document_ids": list(document_ids) if document_ids else None,
            },
        )

        hits = await qdrant.search(
            question, user_id=user_id, limit=top_k, document_ids=document_ids
        )
        hits = [h for h in hits if h.get("score", 0.0) >= min_score]
        hits = _fit_to_budget(hits, CONTEXT_TOKENS)

        names = await _filenames([h["document_id"] for h in hits])

        sources = [
            Source(
                number=index,
                chunk_id=hit["id"],
                document_id=hit["document_id"],
                filename=names.get(hit["document_id"], "unknown"),
                content_type=hit.get("content_type", "text"),
                pages=hit.get("pages") or [],
                heading_path=hit.get("heading_path") or [],
                score=float(hit.get("score", 0.0)),
                image_path=_asset_path(
                    hit.get("image_path"), user_id, hit["document_id"]
                ),
                content=hit.get("content") or "",
            )
            for index, hit in enumerate(hits, start=1)
        ]

        tracing.record(span, output=[_traced(source) for source in sources])
        return sources


def build_messages(
    question: str,
    sources: Sequence[Source],
    history: Sequence[tuple[str, str]] = (),
) -> list[dict[str, str]]:
    rendered = [
        prompts.format_source(s.number, s.heading_path, s.pages, s.content)
        for s in sources
    ]

    system = prompts.SYSTEM if not history else f"{prompts.SYSTEM}\n\n{prompts.MEMORY}"
    messages = [{"role": "system", "content": system}]
    for role, content in history:
        text = prompts.strip_citations(content) if role == "assistant" else content
        messages.append({"role": role, "content": text})

    messages.append(
        {"role": "user", "content": prompts.build_user_message(question, rendered)}
    )
    return messages


async def answer(
    question: str,
    user_id: str,
    top_k: int = TOP_K,
    document_ids: Sequence[str] | None = None,
) -> Answer:
    sources = await retrieve(question, user_id, top_k=top_k, document_ids=document_ids)

    if not sources:
        return Answer(
            question=question, text=prompts.NO_CONTEXT, sources=[], grounded=False
        )

    completion: Completion = await complete(build_messages(question, sources))

    return Answer(
        question=question,
        text=completion.text,
        sources=sources,
        model=completion.model,
        usage=completion.usage,
    )