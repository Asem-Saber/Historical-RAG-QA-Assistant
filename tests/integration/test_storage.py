import uuid

import pytest
from botocore.exceptions import BotoCoreError, ClientError

from src.db import storage

pytestmark = pytest.mark.s3


@pytest.fixture(scope="module", autouse=True)
def require_s3():
    try:
        storage._ensure_bucket(storage.S3_BUCKET)
    except (ClientError, BotoCoreError, OSError) as exc:
        pytest.skip(f"object storage unavailable: {exc}")


@pytest.fixture
def prefix():
    user, document = "test-user", uuid.uuid4().hex
    yield user, document
    storage._delete_prefix(storage.S3_BUCKET, storage.document_prefix(user, document))


async def test_bytes_round_trip(prefix):
    user, document = prefix
    uri = await storage.put_bytes(
        storage.raw_key(user, document), b"%PDF-1.7 payload", content_type="application/pdf"
    )

    assert uri.startswith("s3://")
    assert await storage.get_bytes(uri) == b"%PDF-1.7 payload"
    assert await storage.exists(uri) is True


async def test_json_round_trip_preserves_unicode(prefix):
    user, document = prefix
    payload = {"rtl": True, "text": "مادة ١", "elements": [1, 2, 3]}

    uri = await storage.put_json(storage.parsed_key(user, document), payload)
    assert await storage.get_json(uri) == payload


async def test_missing_object_raises_object_not_found(prefix):
    user, document = prefix
    uri = storage.to_uri(f"{storage.document_prefix(user, document)}absent.json")

    assert await storage.exists(uri) is False
    with pytest.raises(storage.ObjectNotFound):
        await storage.get_bytes(uri)


async def test_list_and_delete_prefix(prefix):
    user, document = prefix
    await storage.put_bytes(storage.raw_key(user, document), b"pdf")
    await storage.put_json(storage.parsed_key(user, document), {"a": 1})
    await storage.put_json(storage.chunks_key(user, document), [{"i": 0}])
    await storage.put_bytes(storage.image_key(user, document, 1), b"\x89PNG")

    keys = await storage.list_keys(storage.document_prefix(user, document))
    assert len(keys) == 4
    assert all(k.startswith(f"{user}/{document}/") for k in keys)

    assert await storage.delete_prefix(storage.document_prefix(user, document)) == 4
    assert await storage.list_keys(storage.document_prefix(user, document)) == []


async def test_delete_prefix_on_empty_prefix_is_zero(prefix):
    user, document = prefix
    assert await storage.delete_prefix(storage.document_prefix(user, document)) == 0


async def test_one_document_prefix_does_not_touch_another(prefix):
    user, document = prefix
    other = uuid.uuid4().hex
    try:
        await storage.put_bytes(storage.raw_key(user, document), b"mine")
        await storage.put_bytes(storage.raw_key(user, other), b"theirs")

        await storage.delete_prefix(storage.document_prefix(user, document))

        assert await storage.exists(storage.to_uri(storage.raw_key(user, other))) is True
    finally:
        storage._delete_prefix(storage.S3_BUCKET, storage.document_prefix(user, other))


async def test_fileobj_upload(prefix, tmp_path):
    user, document = prefix
    source = tmp_path / "doc.pdf"
    source.write_bytes(b"%PDF-1.7 " + b"x" * 10_000)

    with source.open("rb") as handle:
        uri = await storage.put_fileobj(
            storage.raw_key(user, document), handle, content_type="application/pdf"
        )

    assert await storage.get_bytes(uri) == source.read_bytes()
