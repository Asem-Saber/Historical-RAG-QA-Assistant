from fastapi import APIRouter, HTTPException, Query, status

from src.api.dependencies import CurrentUser, SessionDep
from src.core.config import API_MAX_PAGE_SIZE, API_PAGE_SIZE
from src.core.schemas import (
    ChatSessionCreate,
    ChatSessionDetail,
    ChatSessionResponse,
    ChatSessionUpdate,
)
from src.db import chats
from src.db.models import ChatSession

router = APIRouter(prefix="/chat/sessions", tags=["chat"])

NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "chat session not found")


@router.post("", response_model=ChatSessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: ChatSessionCreate, user: CurrentUser, session: SessionDep
) -> ChatSession:
    return await chats.create(
        session,
        user.id,
        title=payload.title,
        document_ids=payload.document_ids,
        remember=payload.remember,
    )


@router.get("", response_model=list[ChatSessionResponse])
async def list_sessions(
    user: CurrentUser,
    session: SessionDep,
    limit: int = Query(API_PAGE_SIZE, ge=1, le=API_MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
) -> list[ChatSession]:
    return await chats.list_for_user(session, user.id, limit=limit, offset=offset)


@router.get("/{session_id}", response_model=ChatSessionDetail)
async def get_session(
    session_id: str, user: CurrentUser, session: SessionDep
) -> ChatSession:
    found = await chats.get_with_messages(session, session_id, user.id)
    if found is None:
        raise NOT_FOUND
    return found


@router.patch("/{session_id}", response_model=ChatSessionResponse)
async def update_session(
    session_id: str,
    payload: ChatSessionUpdate,
    user: CurrentUser,
    session: SessionDep,
) -> ChatSession:
    found = await chats.get(session, session_id, user.id)
    if found is None:
        raise NOT_FOUND

    changes = payload.model_dump(exclude_unset=True)
    if changes.get("title") is not None:
        found.title = changes["title"]
    if "document_ids" in changes:
        found.document_ids = changes["document_ids"]
    if changes.get("remember") is not None:
        found.remember = changes["remember"]
    await session.flush()
    return found


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str, user: CurrentUser, session: SessionDep
) -> None:
    found = await chats.get(session, session_id, user.id)
    if found is None:
        raise NOT_FOUND
    await chats.remove(session, session_id)
