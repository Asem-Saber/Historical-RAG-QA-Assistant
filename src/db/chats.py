import uuid
from datetime import UTC, datetime
from typing import Any, Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.config import CHAT_MEMORY_MESSAGES, CHAT_TITLE_CHARS
from src.db.models import ChatMessage, ChatSession

DEFAULT_TITLE = "New Chat"


def new_id() -> str:
    return uuid.uuid4().hex


def derive_title(question: str, limit: int = CHAT_TITLE_CHARS) -> str:
    text = " ".join(question.split())
    if not text:
        return DEFAULT_TITLE
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


async def create(
    session: AsyncSession,
    user_id: str,
    title: str | None = None,
    document_ids: Sequence[str] | None = None,
    session_id: str | None = None,
) -> ChatSession:
    record = ChatSession(
        id=session_id or new_id(),
        user_id=user_id,
        title=title or DEFAULT_TITLE,
        document_ids=list(document_ids) if document_ids is not None else None,
    )
    session.add(record)
    await session.flush()
    return record


async def get(
    session: AsyncSession, session_id: str, user_id: str
) -> ChatSession | None:
    found = await session.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user_id
        )
    )
    return found.scalar_one_or_none()


async def get_with_messages(
    session: AsyncSession, session_id: str, user_id: str
) -> ChatSession | None:
    found = await session.execute(
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        .options(selectinload(ChatSession.messages))
    )
    return found.scalar_one_or_none()


async def list_for_user(
    session: AsyncSession, user_id: str, limit: int, offset: int
) -> list[ChatSession]:
    found = await session.execute(
        select(ChatSession)
        .where(ChatSession.user_id == user_id)
        .order_by(ChatSession.updated_at.desc(), ChatSession.id)
        .limit(limit)
        .offset(offset)
    )
    return list(found.scalars().all())


async def remove(session: AsyncSession, session_id: str) -> None:
    await session.execute(delete(ChatSession).where(ChatSession.id == session_id))


async def add_message(
    session: AsyncSession,
    session_id: str,
    role: str,
    content: str,
    sources: list[dict[str, Any]] | None = None,
) -> ChatMessage:
    message = ChatMessage(
        session_id=session_id, role=role, content=content, sources=sources
    )
    session.add(message)
    await session.flush()
    return message


async def recent_messages(
    session: AsyncSession, session_id: str, limit: int = CHAT_MEMORY_MESSAGES
) -> list[ChatMessage]:
    if limit <= 0:
        return []
    found = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
    )
    return list(reversed(found.scalars().all()))


async def touch(session: AsyncSession, session_id: str) -> None:
    await session.execute(
        update(ChatSession)
        .where(ChatSession.id == session_id)
        .values(updated_at=datetime.now(UTC))
    )
