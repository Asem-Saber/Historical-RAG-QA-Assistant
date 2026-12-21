from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from temporalio.client import WorkflowExecutionStatus
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from src.api.dependencies import get_current_user
from src.api.main import app
from src.api.routes import documents as route
from src.db.models import DocumentStatus

API = "http://test/api/v1"


def a_document(document_id="d1", user_id="u1", status=DocumentStatus.FAILED):
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=document_id,
        user_id=user_id,
        filename="attention.pdf",
        status=status.value,
        chunk_count=12,
        file_size=1024,
        mime_type="application/pdf",
        content_hash="abc",
        error_message="it went wrong",
        storage_uri="s3://quire/u1/d1/raw.pdf",
        created_at=now,
        updated_at=now,
    )


@pytest.fixture
def swept(monkeypatch):
    calls = {"qdrant": [], "derived": [], "started": [], "temporal": None}

    async def delete_document(user_id, document_id):
        calls["qdrant"].append((user_id, document_id))

    async def delete_derived(user_id, document_id):
        calls["derived"].append((user_id, document_id))
        return 3

    async def exists(uri):
        return calls.get("missing") != uri

    async def start_workflow(run, params, id, task_queue):
        calls["started"].append((params, id, task_queue))
        return SimpleNamespace(id=id)

    async def describe():
        if calls["temporal"] is None:
            raise RPCError("not found", RPCStatusCode.NOT_FOUND, b"")
        return SimpleNamespace(status=calls["temporal"])

    async def get_shared_client():
        return SimpleNamespace(
            start_workflow=start_workflow,
            get_workflow_handle=lambda wid: SimpleNamespace(describe=describe),
        )

    monkeypatch.setattr(route.qdrant, "delete_document", delete_document)
    monkeypatch.setattr(route.storage, "delete_derived", delete_derived)
    monkeypatch.setattr(route.storage, "exists", exists)
    monkeypatch.setattr(route, "get_shared_client", get_shared_client)
    return calls


@pytest.fixture
async def client(stub_db):
    stub_db.rows["d1"] = a_document()
    stub_db.rows["d2"] = a_document("d2", user_id="someone-else")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.pop(get_current_user, None)


async def test_a_failed_document_is_sent_back_through_ingestion(client, swept, stub_db):
    response = await client.post(f"{API}/documents/d1/reingest")

    assert response.status_code == 202
    body = response.json()
    assert body["ingesting"] is True
    assert body["workflow_id"] == "ingest-d1"
    assert stub_db.rows["d1"].status == DocumentStatus.PENDING.value
    assert stub_db.rows["d1"].error_message is None
    assert stub_db.rows["d1"].chunk_count == 0


async def test_the_old_vectors_and_artifacts_are_cleared_first(client, swept):
    await client.post(f"{API}/documents/d1/reingest")

    assert swept["qdrant"] == [("u1", "d1")]
    assert swept["derived"] == [("u1", "d1")]


async def test_the_raw_file_is_the_one_thing_kept(client, swept):
    await client.post(f"{API}/documents/d1/reingest")

    params, _, _ = swept["started"][0]
    assert params.storage_uri == "s3://quire/u1/d1/raw.pdf"


async def test_parse_options_reach_the_workflow(client, swept):
    await client.post(
        f"{API}/documents/d1/reingest",
        json={"rtl": True, "fix_digits": True, "describe_pictures": False},
    )

    params, _, _ = swept["started"][0]
    assert (params.rtl, params.fix_digits, params.describe_pictures) == (
        True,
        True,
        False,
    )


async def test_the_options_are_optional(client, swept):
    await client.post(f"{API}/documents/d1/reingest")

    params, _, _ = swept["started"][0]
    assert (params.rtl, params.fix_digits, params.describe_pictures) == (
        None,
        False,
        None,
    )


async def test_a_ready_document_can_be_rebuilt(client, swept, stub_db):
    stub_db.rows["d1"].status = DocumentStatus.READY.value

    assert (await client.post(f"{API}/documents/d1/reingest")).status_code == 202


async def test_a_run_already_under_way_is_refused(client, swept):
    swept["temporal"] = WorkflowExecutionStatus.RUNNING

    response = await client.post(f"{API}/documents/d1/reingest")

    assert response.status_code == 409
    assert swept["qdrant"] == []
    assert swept["derived"] == []


@pytest.mark.parametrize(
    "finished",
    [
        WorkflowExecutionStatus.COMPLETED,
        WorkflowExecutionStatus.FAILED,
        WorkflowExecutionStatus.TERMINATED,
        WorkflowExecutionStatus.TIMED_OUT,
        WorkflowExecutionStatus.CANCELED,
    ],
)
async def test_a_closed_workflow_does_not_block_a_retry(client, swept, finished):
    swept["temporal"] = finished

    assert (await client.post(f"{API}/documents/d1/reingest")).status_code == 202


async def test_a_row_stuck_mid_ingest_can_still_be_retried(client, swept, stub_db):
    stub_db.rows["d1"].status = DocumentStatus.PARSING.value
    swept["temporal"] = WorkflowExecutionStatus.TERMINATED

    assert (await client.post(f"{API}/documents/d1/reingest")).status_code == 202


async def test_nothing_is_deleted_when_the_original_is_gone(client, swept):
    swept["missing"] = "s3://quire/u1/d1/raw.pdf"

    response = await client.post(f"{API}/documents/d1/reingest")

    assert response.status_code == 409
    assert "upload it again" in response.json()["detail"]
    assert swept["qdrant"] == []
    assert swept["derived"] == []


async def test_losing_the_race_to_start_is_a_409(client, swept, stub_db, monkeypatch):
    async def refuse(*args, **kwargs):
        raise WorkflowAlreadyStartedError("ingest-d1", "DocumentIngestionWorkflow")

    async def vanished():
        raise RPCError("not found", RPCStatusCode.NOT_FOUND, b"")

    async def get_shared_client():
        return SimpleNamespace(
            start_workflow=refuse,
            get_workflow_handle=lambda wid: SimpleNamespace(describe=vanished),
        )

    monkeypatch.setattr(route, "get_shared_client", get_shared_client)

    response = await client.post(f"{API}/documents/d1/reingest")

    assert response.status_code == 409
    assert stub_db.rows["d1"].status == DocumentStatus.FAILED.value
    assert "still running" in stub_db.rows["d1"].error_message


async def test_an_unreachable_temporal_changes_nothing(
    client, swept, stub_db, monkeypatch
):
    async def unreachable():
        raise RuntimeError("no route to temporal")

    monkeypatch.setattr(route, "get_shared_client", unreachable)

    response = await client.post(f"{API}/documents/d1/reingest")

    assert response.status_code == 503
    assert swept["qdrant"] == []
    assert swept["derived"] == []
    assert stub_db.rows["d1"].error_message == "it went wrong"
    assert stub_db.rows["d1"].chunk_count == 12


async def test_another_users_document_is_a_404(client, swept):
    assert (await client.post(f"{API}/documents/d2/reingest")).status_code == 404
    assert swept["qdrant"] == []


async def test_an_unknown_document_is_a_404(client, swept):
    assert (await client.post(f"{API}/documents/nope/reingest")).status_code == 404
