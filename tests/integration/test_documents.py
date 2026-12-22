import pytest
from sqlalchemy import delete, text

from src.db import documents
from src.db.models import Document, DocumentStatus, User
from src.db.session import get_sessionmaker

pytestmark = pytest.mark.postgres


def payload(content_hash: str, **overrides) -> dict:
    return {
        "content_hash": content_hash,
        "filename": "report.pdf",
        "storage_uri": "s3://rag-uploads/u/d/raw.pdf",
        "file_size": 1234,
        "mime_type": "application/pdf",
        **overrides,
    }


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
async def user(session, new_user):
    record = new_user()
    session.add(record)
    await session.flush()
    yield record
    await session.execute(delete(User).where(User.id == record.id))
    await session.commit()


async def test_new_document_is_claimed_for_ingestion(session, user):
    claim = await documents.claim(session, user.id, **payload("a" * 64))

    assert claim.ingest is True
    assert claim.document.status == DocumentStatus.PENDING
    assert claim.document.content_hash == "a" * 64


async def test_same_bytes_twice_returns_the_first_document(session, user):
    first = await documents.claim(session, user.id, **payload("b" * 64))
    second = await documents.claim(session, user.id, **payload("b" * 64, filename="copy.pdf"))

    assert second.ingest is False
    assert second.document.id == first.document.id
    assert second.document.filename == "report.pdf"


async def test_ready_document_is_not_reingested(session, user):
    claim = await documents.claim(session, user.id, **payload("c" * 64))
    claim.document.status = DocumentStatus.READY.value
    claim.document.chunk_count = 42
    await session.flush()

    again = await documents.claim(session, user.id, **payload("c" * 64))
    assert again.ingest is False
    assert again.document.chunk_count == 42


async def test_failed_document_is_reset_and_reingested(session, user):
    claim = await documents.claim(session, user.id, **payload("d" * 64))
    claim.document.status = DocumentStatus.FAILED.value
    claim.document.error_message = "boom"
    claim.document.chunk_count = 7
    await session.flush()

    retry = await documents.claim(session, user.id, **payload("d" * 64))

    assert retry.ingest is True
    assert retry.document.id == claim.document.id
    assert retry.document.status == DocumentStatus.PENDING
    assert retry.document.error_message is None
    assert retry.document.chunk_count == 0


async def test_same_hash_for_a_different_user_is_a_separate_document(
    session, user, new_user
):
    other = new_user()
    session.add(other)
    await session.flush()

    mine = await documents.claim(session, user.id, **payload("e" * 64))
    theirs = await documents.claim(session, other.id, **payload("e" * 64))

    assert theirs.ingest is True
    assert theirs.document.id != mine.document.id

    await session.execute(delete(Document).where(Document.user_id == other.id))
    await session.execute(delete(User).where(User.id == other.id))


async def test_set_status_updates_fields(session, user):
    claim = await documents.claim(session, user.id, **payload("f" * 64))
    await documents.set_status(
        session, claim.document.id, DocumentStatus.INDEXING, chunk_count=11
    )
    await session.flush()
    await session.refresh(claim.document)

    assert claim.document.status == DocumentStatus.INDEXING
    assert claim.document.chunk_count == 11


async def test_reaching_ready_stamps_indexed_at(session, user):
    claim = await documents.claim(session, user.id, **payload("1" * 64))
    await documents.set_status(session, claim.document.id, DocumentStatus.READY)
    await session.flush()
    await session.refresh(claim.document)

    assert claim.document.indexed_at is not None


async def test_get_by_hash_misses_cleanly(session, user):
    assert await documents.get_by_hash(session, user.id, "0" * 64) is None
