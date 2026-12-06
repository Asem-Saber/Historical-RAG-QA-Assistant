import uuid

import pytest
from sqlalchemy import delete, func, select, text

from src.db import chats
from src.db.models import ChatMessage, ChatSession, User
from src.db.session import get_sessionmaker

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="session", autouse=True)
async def require_postgres():
    try:
        async with get_sessionmaker()() as session:
            await session.execute(text("select 1"))
    except Exception as exc:
        pytest.skip(f"postgres unavailable: {exc}")


@pytest.fixture
async def session():
    async with get_sessionmaker()() as s:
        yield s
        await s.rollback()


@pytest.fixture
async def user(session):
    record = User(email=f"{uuid.uuid4().hex}@test.local", hashed_password="x")
    session.add(record)
    await session.flush()
    yield record
    await session.execute(delete(User).where(User.id == record.id))
    await session.commit()


async def test_a_new_session_defaults_to_an_unscoped_new_chat(session, user):
    created = await chats.create(session, user.id)

    assert created.title == "New Chat"
    assert created.document_ids is None


async def test_the_document_scope_round_trips(session, user):
    created = await chats.create(session, user.id, document_ids=["doc-a", "doc-b"])
    await session.commit()
    session.expunge_all()

    loaded = await chats.get(session, created.id, user.id)

    assert loaded.document_ids == ["doc-a", "doc-b"]


async def test_messages_come_back_in_order_with_their_sources(session, user):
    created = await chats.create(session, user.id, title="Q3")
    sources = [{"number": 1, "chunk_id": "c1", "document_id": "d1", "filename": "d.pdf"}]
    await chats.add_message(session, created.id, "user", "why?")
    await chats.add_message(session, created.id, "assistant", "because [1]", sources=sources)
    await session.commit()
    session.expunge_all()

    loaded = await chats.get_with_messages(session, created.id, user.id)

    assert [(m.role, m.content) for m in loaded.messages] == [
        ("user", "why?"),
        ("assistant", "because [1]"),
    ]
    assert loaded.messages[0].sources is None
    assert loaded.messages[1].sources == sources


async def test_another_users_session_is_invisible(session, user):
    other = User(email=f"{uuid.uuid4().hex}@test.local", hashed_password="x")
    session.add(other)
    await session.flush()
    created = await chats.create(session, user.id)

    assert await chats.get(session, created.id, other.id) is None
    assert await chats.get_with_messages(session, created.id, other.id) is None
    assert await chats.list_for_user(session, other.id, limit=10, offset=0) == []

    await session.execute(delete(User).where(User.id == other.id))


async def test_listing_puts_the_most_recently_touched_first(session, user):
    first = await chats.create(session, user.id, title="first")
    await chats.create(session, user.id, title="second")
    await chats.touch(session, first.id)
    await session.flush()

    listed = await chats.list_for_user(session, user.id, limit=10, offset=0)

    paged = await chats.list_for_user(session, user.id, limit=1, offset=1)

    assert [s.title for s in listed] == ["first", "second"]
    assert [s.title for s in paged] == ["second"]


async def test_deleting_a_session_takes_its_messages(session, user):
    created = await chats.create(session, user.id)
    await chats.add_message(session, created.id, "user", "why?")
    await session.flush()

    await chats.remove(session, created.id)
    await session.flush()

    remaining = await session.execute(
        select(func.count()).select_from(ChatMessage).where(
            ChatMessage.session_id == created.id
        )
    )
    assert remaining.scalar_one() == 0
    assert await session.get(ChatSession, created.id) is None
