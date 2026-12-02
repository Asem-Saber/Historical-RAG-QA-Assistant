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
