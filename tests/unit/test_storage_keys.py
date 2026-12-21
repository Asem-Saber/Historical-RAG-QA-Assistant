import pytest

from src.core.config import S3_BUCKET
from src.db import storage


def test_document_prefix_groups_by_user_then_document():
    assert storage.document_prefix("u1", "d1") == "u1/d1/"


def test_key_helpers_share_the_prefix():
    prefix = storage.document_prefix("u1", "d1")
    for key in (
        storage.raw_key("u1", "d1"),
        storage.parsed_key("u1", "d1"),
        storage.chunks_key("u1", "d1"),
        storage.image_key("u1", "d1", 3),
    ):
        assert key.startswith(prefix)

    assert storage.raw_key("u1", "d1") == "u1/d1/raw.pdf"
    assert storage.raw_key("u1", "d1", ".docx") == "u1/d1/raw.docx"
    assert storage.image_key("u1", "d1", 3) == "u1/d1/images/picture-3.png"


def test_to_uri_uses_the_configured_bucket():
    assert storage.to_uri("u1/d1/raw.pdf") == f"s3://{S3_BUCKET}/u1/d1/raw.pdf"
    assert storage.to_uri("k", bucket="other") == "s3://other/k"


def test_from_uri_round_trips():
    key = "u1/d1/parsed.json"
    assert storage.from_uri(storage.to_uri(key)) == (S3_BUCKET, key)
    assert storage.from_uri("s3://other/a/b.json") == ("other", "a/b.json")


def test_from_uri_accepts_a_bare_key():
    assert storage.from_uri("u1/d1/raw.pdf") == (S3_BUCKET, "u1/d1/raw.pdf")
    assert storage.from_uri("/u1/d1/raw.pdf") == (S3_BUCKET, "u1/d1/raw.pdf")


@pytest.mark.parametrize("uri", ["s3://", "s3://bucket", "s3://bucket/"])
def test_from_uri_rejects_malformed(uri):
    with pytest.raises(storage.StorageError):
        storage.from_uri(uri)


def test_object_not_found_is_a_storage_error():
    assert issubclass(storage.ObjectNotFound, storage.StorageError)


class FakeS3:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    def delete_objects(self, Bucket, Delete):  # noqa: N803
        self.deleted.extend(item["Key"] for item in Delete["Objects"])


@pytest.fixture
def bucket_holding(monkeypatch):
    def install(keys):
        client = FakeS3()
        monkeypatch.setattr(storage, "_list_keys", lambda bucket, prefix: list(keys))
        monkeypatch.setattr(storage, "get_client", lambda: client)
        return client

    return install


async def test_delete_derived_spares_the_original_file(bucket_holding):
    client = bucket_holding(
        [
            "u1/d1/raw.pdf",
            "u1/d1/parsed.json",
            "u1/d1/chunks.json",
            "u1/d1/images/picture-0.png",
        ]
    )

    removed = await storage.delete_derived("u1", "d1")

    assert removed == 3
    assert "u1/d1/raw.pdf" not in client.deleted
    assert sorted(client.deleted) == [
        "u1/d1/chunks.json",
        "u1/d1/images/picture-0.png",
        "u1/d1/parsed.json",
    ]


async def test_delete_prefix_still_takes_everything(bucket_holding):
    client = bucket_holding(["u1/d1/raw.pdf", "u1/d1/parsed.json"])

    removed = await storage.delete_prefix(storage.document_prefix("u1", "d1"))

    assert removed == 2
    assert "u1/d1/raw.pdf" in client.deleted
