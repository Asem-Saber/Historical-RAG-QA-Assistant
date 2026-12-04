import json
import logging

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from src.agent import prompts, rag
from src.agent.llm import LLMError, NotConfigured, RateLimited, stream
from src.api.dependencies import CurrentUser
from src.core.schemas import ChatRequest, ChatResponse, SourceResponse
from src.db.embeddings import EmbeddingError

log = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def event(name: str, payload: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def upstream_error(exc: Exception) -> HTTPException:
    if isinstance(exc, NotConfigured):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "the model is not configured")
    if isinstance(exc, RateLimited):
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "the model is rate limited")
    return HTTPException(status.HTTP_502_BAD_GATEWAY, "the model could not be reached")


async def gather_sources(request: ChatRequest, user_id: str) -> list[rag.Source]:
    try:
        return await rag.retrieve(
            request.question,
            user_id,
            top_k=request.top_k,
            document_ids=request.document_ids,
        )
    except (EmbeddingError, LLMError) as exc:
        log.warning("retrieval failed for %s: %s", user_id, exc)
        raise upstream_error(exc) from exc


@router.post("", response_model=ChatResponse)
async def chat(request: ChatRequest, user: CurrentUser) -> ChatResponse:
    sources = await gather_sources(request, user.id)

    if not sources:
        return ChatResponse(
            question=request.question, answer=prompts.NO_CONTEXT, grounded=False
        )

    try:
        completion = await rag.complete(rag.build_messages(request.question, sources))
    except LLMError as exc:
        log.warning("completion failed for %s: %s", user.id, exc)
        raise upstream_error(exc) from exc

    return ChatResponse(
        question=request.question,
        answer=completion.text,
        grounded=True,
        model=completion.model,
        usage=completion.usage,
        cited=rag.cited(completion.text),
        sources=[SourceResponse(**source.to_dict()) for source in sources],
    )


@router.post("/stream")
async def chat_stream(request: ChatRequest, user: CurrentUser) -> StreamingResponse:
    sources = await gather_sources(request, user.id)

    async def events():
        yield event("sources", {"sources": [source.to_dict() for source in sources]})

        if not sources:
            yield event("token", {"text": prompts.NO_CONTEXT})
            yield event("done", {"grounded": False, "model": "", "usage": {}, "cited": []})
            return

        info: dict = {}
        parts: list[str] = []
        try:
            async for piece in stream(
                rag.build_messages(request.question, sources), info=info
            ):
                parts.append(piece)
                yield event("token", {"text": piece})
        except LLMError as exc:
            log.warning("chat stream failed for %s: %s", user.id, exc)
            yield event("error", {"detail": "the model could not be reached"})
            return

        yield event(
            "done",
            {
                "grounded": True,
                "model": info.get("model", ""),
                "usage": info.get("usage", {}),
                "cited": rag.cited("".join(parts)),
            },
        )

    return StreamingResponse(
        events(), media_type="text/event-stream", headers=SSE_HEADERS
    )
