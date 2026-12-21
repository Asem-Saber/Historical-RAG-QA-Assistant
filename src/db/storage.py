import asyncio
import json
from collections.abc import Iterable
from functools import lru_cache
from typing import Any, BinaryIO
from urllib.parse import urlparse

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from src.core.config import (
    S3_ACCESS_KEY,
    S3_BUCKET,
    S3_ENDPOINT_URL,
    S3_REGION,
    S3_SECRET_KEY,
)

DELETE_BATCH = 1000
NOT_FOUND_CODES = {"404", "NoSuchKey", "NoSuchBucket"}


class StorageError(Exception):
    pass


class ObjectNotFound(StorageError):
    pass


@lru_cache(maxsize=1)
def get_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT_URL,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
        region_name=S3_REGION,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 3, "mode": "standard"},
            connect_timeout=5,
            read_timeout=60,
        ),
    )


def document_prefix(user_id: str, document_id: str) -> str:
    return f"{user_id}/{document_id}/"


def raw_key(user_id: str, document_id: str, suffix: str = ".pdf") -> str:
    return f"{document_prefix(user_id, document_id)}raw{suffix}"


def parsed_key(user_id: str, document_id: str) -> str:
    return f"{document_prefix(user_id, document_id)}parsed.json"


def chunks_key(user_id: str, document_id: str) -> str:
    return f"{document_prefix(user_id, document_id)}chunks.json"


def image_key(user_id: str, document_id: str, index: int) -> str:
    return f"{document_prefix(user_id, document_id)}images/picture-{index}.png"


def to_uri(key: str, bucket: str = S3_BUCKET) -> str:
    return f"s3://{bucket}/{key}"


def from_uri(uri: str) -> tuple[str, str]:
    if not uri.startswith("s3://"):
        return S3_BUCKET, uri.lstrip("/")
    parsed = urlparse(uri)
    key = parsed.path.lstrip("/")
    if not parsed.netloc or not key:
        raise StorageError(f"malformed storage uri: {uri!r}")
    return parsed.netloc, key


def _is_not_found(exc: ClientError) -> bool:
    error = exc.response.get("Error", {})
    return str(error.get("Code")) in NOT_FOUND_CODES


def _ensure_bucket(bucket: str) -> None:
    client = get_client()
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as exc:
        if not _is_not_found(exc):
            raise
        client.create_bucket(Bucket=bucket)


def _put_bytes(key: str, data: bytes, bucket: str, content_type: str) -> str:
    get_client().put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)
    return to_uri(key, bucket)


def _put_fileobj(key: str, fileobj: BinaryIO, bucket: str, content_type: str) -> str:
    get_client().upload_fileobj(
        fileobj, bucket, key, ExtraArgs={"ContentType": content_type}
    )
    return to_uri(key, bucket)


def _get_bytes(bucket: str, key: str) -> bytes:
    try:
        return get_client().get_object(Bucket=bucket, Key=key)["Body"].read()
    except ClientError as exc:
        if _is_not_found(exc):
            raise ObjectNotFound(to_uri(key, bucket)) from exc
        raise


def _exists(bucket: str, key: str) -> bool:
    try:
        get_client().head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        if _is_not_found(exc):
            return False
        raise
    return True


def _list_keys(bucket: str, prefix: str) -> list[str]:
    paginator = get_client().get_paginator("list_objects_v2")
    keys: list[str] = []
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        keys.extend(item["Key"] for item in page.get("Contents", []))
    return keys


def _delete_prefix(bucket: str, prefix: str, keep: frozenset[str] = frozenset()) -> int:
    client = get_client()
    keys = [key for key in _list_keys(bucket, prefix) if key not in keep]
    for start in range(0, len(keys), DELETE_BATCH):
        batch = keys[start : start + DELETE_BATCH]
        client.delete_objects(
            Bucket=bucket, Delete={"Objects": [{"Key": k} for k in batch]}
        )
    return len(keys)


def put_bytes_sync(
    key: str,
    data: bytes,
    bucket: str = S3_BUCKET,
    content_type: str = "application/octet-stream",
) -> str:
    # For callers already on a worker thread, such as the parser's image
    # callback, where awaiting is not possible.
    return _put_bytes(key, data, bucket, content_type)


async def ensure_bucket(bucket: str = S3_BUCKET) -> None:
    await asyncio.to_thread(_ensure_bucket, bucket)


async def put_bytes(
    key: str,
    data: bytes,
    bucket: str = S3_BUCKET,
    content_type: str = "application/octet-stream",
) -> str:
    return await asyncio.to_thread(_put_bytes, key, data, bucket, content_type)


async def put_fileobj(
    key: str,
    fileobj: BinaryIO,
    bucket: str = S3_BUCKET,
    content_type: str = "application/octet-stream",
) -> str:
    return await asyncio.to_thread(_put_fileobj, key, fileobj, bucket, content_type)


async def put_json(key: str, payload: Any, bucket: str = S3_BUCKET) -> str:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return await asyncio.to_thread(_put_bytes, key, data, bucket, "application/json")


async def get_bytes(uri: str) -> bytes:
    bucket, key = from_uri(uri)
    return await asyncio.to_thread(_get_bytes, bucket, key)


async def get_json(uri: str) -> Any:
    return json.loads((await get_bytes(uri)).decode("utf-8"))


async def exists(uri: str) -> bool:
    bucket, key = from_uri(uri)
    return await asyncio.to_thread(_exists, bucket, key)


async def list_keys(prefix: str, bucket: str = S3_BUCKET) -> list[str]:
    return await asyncio.to_thread(_list_keys, bucket, prefix)


async def delete_prefix(
    prefix: str, bucket: str = S3_BUCKET, keep: Iterable[str] = ()
) -> int:
    return await asyncio.to_thread(_delete_prefix, bucket, prefix, frozenset(keep))


async def delete_derived(
    user_id: str, document_id: str, bucket: str = S3_BUCKET
) -> int:
    return await delete_prefix(
        document_prefix(user_id, document_id),
        bucket,
        keep=[raw_key(user_id, document_id)],
    )