import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.agent import prompts, rag
from src.agent.llm import LLMError, NotConfigured, RateLimited, stream
from src.api.dependencies import CurrentUser, SessionDep, by_user
from src.api.sse import HEADERS, event
from src.core import tracing
from src.core.schemas import ChatRequest, ChatResponse, SourceResponse
from src.db import chats
from src.db.embeddings import EmbeddingError
from src.db.models import ChatSession
from src.db.session import session_scope

log = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


def upstream_error(exc: Exception) -> HTTPException:
    if isinstance(exc, NotConfigured):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "the model is not configured")
    if isinstance(exc, RateLimited):
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "the model is rate limited")
    return HTTPException(status.HTTP_502_BAD_GATEWAY, "the model could not be reached")


async def load_session(
    db: AsyncSession, request: ChatRequest, user_id: str
) -> tuple[ChatSession | None, list[str] | None]:
    existing = None
    if request.session_id:
        existing = await chats.get(db, request.session_id, user_id)
        if existing is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "chat session not found")

    if request.scopes_documents:
        return existing, request.document_ids
    return existing, existing.document_ids if existing else None


async def open_turn(
    db: AsyncSession,
    request: ChatRequest,
    user_id: str,
    existing: ChatSession | None,
    session_id: str,
) -> ChatSession:
    chat_session = existing or await chats.create(
        db,
        user_id,
        title=chats.derive_title(request.question),
        session_id=session_id,
    )
    if request.scopes_documents:
        chat_session.document_ids = request.document_ids

    await chats.add_message(db, chat_session.id, "user", request.question)
    await chats.touch(db, chat_session.id)
    await db.commit()
    return chat_session


async def gather_history(
    db: AsyncSession, existing: ChatSession | None
) -> list[tuple[str, str]]:
    if existing is None:
        return []
    prior = await chats.recent_messages(db, existing.id)
    return [(message.role, message.content) for message in prior]


async def gather_sources(
    request: ChatRequest, user_id: str, document_ids: list[str] | None
) -> list[rag.Source]:
    try:
        return await rag.retrieve(
            request.question,
            user_id,
            top_k=request.top_k,
            document_ids=document_ids,
        )
    except (EmbeddingError, LLMError) as exc:
        log.warning("retrieval failed for %s: %s", user_id, exc)
        raise upstream_error(exc) from exc


async def persist_answer(
    session_id: str, text: str, sources: list[dict] | None = None
) -> None:
    async with session_scope() as db:
        await chats.add_message(db, session_id, "assistant", text, sources=sources)
        await chats.touch(db, session_id)


@router.post(
    "", response_model=ChatResponse, dependencies=[Depends(by_user("chat"))]
)
async def chat(request: ChatRequest, user: CurrentUser, db: SessionDep) -> ChatResponse:
    existing, document_ids = await load_session(db, request, user.id)
    session_id = existing.id if existing else chats.new_id()

    with tracing.attributes(
        user_id=user.id,
        session_id=session_id,
        trace_name="chat.answer",
    ), tracing.span("chat.answer") as root:
        tracing.record(root, input=request.question)
        history = await gather_history(db, existing)
        sources = await gather_sources(request, user.id, document_ids)
        chat_session = await open_turn(db, request, user.id, existing, session_id)

        if not sources:
            await chats.add_message(
                db, chat_session.id, "assistant", prompts.NO_CONTEXT, sources=[]
            )
            tracing.record(
                root, output=prompts.NO_CONTEXT, metadata={"grounded": False}
            )
            return ChatResponse(
                question=request.question,
                answer=prompts.NO_CONTEXT,
                grounded=False,
                session_id=chat_session.id,
            )

        try:
            completion = await rag.complete(
                rag.build_messages(request.question, sources, history)
            )
        except LLMError as exc:
            log.warning("completion failed for %s: %s", user.id, exc)
            raise upstream_error(exc) from exc

        rendered = [source.to_dict() for source in sources]
        await chats.add_message(
            db, chat_session.id, "assistant", completion.text, sources=rendered
        )
        tracing.record(root, output=completion.text, metadata={"grounded": True})

        return ChatResponse(
            question=request.question,
            answer=completion.text,
            grounded=True,
            session_id=chat_session.id,
            model=completion.model,
            usage=completion.usage,
            cited=rag.cited(completion.text),
            sources=[SourceResponse(**source) for source in rendered],
        )


@router.post("/stream", dependencies=[Depends(by_user("chat"))])
async def chat_stream(
    request: ChatRequest, user: CurrentUser, db: SessionDep
) -> StreamingResponse:
    existing, document_ids = await load_session(db, request, user.id)
    session_id = existing.id if existing else chats.new_id()

    trace_id = tracing.new_trace_id()
    with tracing.attributes(
        user_id=user.id,
        session_id=session_id,
        trace_name="chat.stream",
    ), tracing.span("chat.prepare", trace_context={"trace_id": trace_id}) as root:
        tracing.record(root, input=request.question)
        history = await gather_history(db, existing)
        sources = await gather_sources(request, user.id, document_ids)
        chat_session = await open_turn(db, request, user.id, existing, session_id)

    title = chat_session.title
    rendered = [source.to_dict() for source in sources]

    async def events():
        yield event("start", {"session_id": session_id, "title": title})
        yield event("sources", {"sources": rendered})

        if not sources:
            await persist_answer(session_id, prompts.NO_CONTEXT, sources=[])
            yield event("token", {"text": prompts.NO_CONTEXT})
            yield event("done", {"grounded": False, "model": "", "usage": {}, "cited": []})
            return

        info: dict = {}
        parts: list[str] = []
        try:
            with tracing.attributes(
                user_id=user.id, session_id=session_id, trace_name="chat.stream"
            ):
                async for piece in stream(
                    rag.build_messages(request.question, sources, history),
                    info=info,
                    trace_context={"trace_id": trace_id},
                ):
                    parts.append(piece)
                    yield event("token", {"text": piece})
        except LLMError as exc:
            log.warning("chat stream failed for %s: %s", user.id, exc)
            yield event("error", {"detail": "the model could not be reached"})
            return

        answer = "".join(parts)
        await persist_answer(session_id, answer, sources=rendered)

        yield event(
            "done",
            {
                "grounded": True,
                "model": info.get("model", ""),
                "usage": info.get("usage", {}),
                "cited": rag.cited(answer),
            },
        )

    return StreamingResponse(
        events(), media_type="text/event-stream", headers=HEADERS
    )
