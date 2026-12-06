import uuid

import pymupdf
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, text

from src.api.main import app
from src.db.models import Document, User
from src.db.session import get_sessionmaker

pytestmark = pytest.mark.postgres

API = "http://test/api/v1"


def a_pdf(text_body: str = "A short report about measurements. " * 20) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_textbox(pymupdf.Rect(40, 40, 360, 400), text_body, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(scope="session", autouse=True)
async def require_postgres():
    try:
        async with get_sessionmaker()() as session:
            await session.execute(text("select 1"))
    except Exception as exc:
        pytest.skip(f"postgres unavailable: {exc}")


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def credentials():
    return {"email": f"{uuid.uuid4().hex}@example.com", "password": "a-good-password"}


@pytest.fixture
async def cleanup():
    emails: list[str] = []
    yield emails
    async with get_sessionmaker()() as session:
        for email in emails:
            found = await session.execute(
                delete(User).where(User.email == email).returning(User.id)
            )
            for (user_id,) in found.all():
                await session.execute(delete(Document).where(Document.user_id == user_id))
        await session.commit()


async def register(client: AsyncClient, credentials: dict, cleanup: list) -> str:
    response = await client.post(f"{API}/auth/register", json=credentials)
    assert response.status_code == 201, response.text
    cleanup.append(credentials["email"])
    return response.json()["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def fake_infra(monkeypatch):
    started: list[str] = []

    class FakeHandle:
        def __init__(self, id):
            self.id = id

    class FakeClient:
        async def start_workflow(self, *args, id, **kwargs):
            started.append(id)
            return FakeHandle(id)

    async def fake_client():
        return FakeClient()

    async def fake_put(key, data, bucket=None, content_type=None):
        return f"s3://rag-uploads/{key}"

    monkeypatch.setattr("src.api.routes.documents.get_shared_client", fake_client)
    monkeypatch.setattr("src.api.routes.documents.storage.put_bytes", fake_put)
    return started


async def test_register_returns_a_usable_token(client, credentials, cleanup):
    token = await register(client, credentials, cleanup)

    me = await client.get(f"{API}/auth/me", headers=auth(token))
    assert me.status_code == 200
    assert me.json()["email"] == credentials["email"]


async def test_duplicate_email_is_rejected(client, credentials, cleanup):
    await register(client, credentials, cleanup)
    again = await client.post(f"{API}/auth/register", json=credentials)
    assert again.status_code == 409


async def test_short_password_is_rejected(client):
    response = await client.post(
        f"{API}/auth/register", json={"email": "x@example.com", "password": "short"}
    )
    assert response.status_code == 422


async def test_login_with_the_right_password(client, credentials, cleanup):
    await register(client, credentials, cleanup)
    response = await client.post(f"{API}/auth/login", json=credentials)
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"


async def test_login_with_the_wrong_password(client, credentials, cleanup):
    await register(client, credentials, cleanup)
    response = await client.post(
        f"{API}/auth/login", json={**credentials, "password": "not-the-password"}
    )
    assert response.status_code == 401


async def test_login_for_an_unknown_user(client):
    response = await client.post(
        f"{API}/auth/login", json={"email": "ghost@example.com", "password": "whatever"}
    )
    assert response.status_code == 401


async def test_protected_routes_need_a_token(client):
    assert (await client.get(f"{API}/auth/me")).status_code == 401
    assert (await client.get(f"{API}/documents")).status_code == 401
    assert (await client.post(f"{API}/documents")).status_code == 401


async def test_a_garbage_token_is_rejected(client):
    response = await client.get(f"{API}/auth/me", headers=auth("not.a.token"))
    assert response.status_code == 401


async def test_upload_accepts_a_pdf_and_starts_a_workflow(
    client, credentials, cleanup, fake_infra
):
    token = await register(client, credentials, cleanup)
    response = await client.post(
        f"{API}/documents",
        headers=auth(token),
        files={"file": ("report.pdf", a_pdf(), "application/pdf")},
    )

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["ingesting"] is True
    assert body["document"]["status"] == "Pending"
    assert body["document"]["filename"] == "report.pdf"
    assert len(body["document"]["content_hash"]) == 64
    assert fake_infra == [f"ingest-{body['document']['id']}"]


async def test_uploading_the_same_bytes_twice_does_not_reingest(
    client, credentials, cleanup, fake_infra
):
    token = await register(client, credentials, cleanup)
    data = a_pdf()

    first = await client.post(
        f"{API}/documents", headers=auth(token), files={"file": ("a.pdf", data, "application/pdf")}
    )
    second = await client.post(
        f"{API}/documents", headers=auth(token), files={"file": ("b.pdf", data, "application/pdf")}
    )

    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json()["ingesting"] is False
    assert second.json()["document"]["id"] == first.json()["document"]["id"]
    assert len(fake_infra) == 1


async def test_non_pdf_is_rejected(client, credentials, cleanup):
    token = await register(client, credentials, cleanup)
    response = await client.post(
        f"{API}/documents",
        headers=auth(token),
        files={"file": ("payload.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")},
    )
    assert response.status_code == 415


async def test_empty_upload_is_rejected(client, credentials, cleanup):
    token = await register(client, credentials, cleanup)
    response = await client.post(
        f"{API}/documents",
        headers=auth(token),
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 400


async def test_one_user_cannot_see_anothers_document(client, cleanup, fake_infra):
    alice = {"email": f"{uuid.uuid4().hex}@example.com", "password": "a-good-password"}
    bob = {"email": f"{uuid.uuid4().hex}@example.com", "password": "a-good-password"}
    alice_token = await register(client, alice, cleanup)
    bob_token = await register(client, bob, cleanup)

    created = await client.post(
        f"{API}/documents",
        headers=auth(alice_token),
        files={"file": ("a.pdf", a_pdf(), "application/pdf")},
    )
    document_id = created.json()["document"]["id"]

    assert (await client.get(f"{API}/documents", headers=auth(bob_token))).json() == []
    seen = await client.get(f"{API}/documents/{document_id}", headers=auth(bob_token))
    assert seen.status_code == 404

    mine = await client.get(f"{API}/documents/{document_id}", headers=auth(alice_token))
    assert mine.status_code == 200
