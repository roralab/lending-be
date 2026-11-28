"""Object storage for uploaded ID photos and documents.

Uploaded files live outside the database; the app only passes object paths and short-lived URLs.
Ported from the Java `storage` package (`ObjectStore`, `MinioObjectStore`, `InMemoryObjectStore`,
`FileUrlSigner`). Two backends, chosen by ``STORAGE_MODE``:

* ``local`` — files under ``STORAGE_DIR``; "presigned" URLs are HMAC-signed app URLs the
  ``/api/files`` route verifies. Good for dev and tests; no external service.
* ``s3`` — any S3-compatible store (MinIO, AWS S3, Cloudflare R2) via boto3; real presigned URLs.

boto3 and local file IO are blocking, so they run in a worker thread to keep the event loop free.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from abc import ABC, abstractmethod
from pathlib import Path

import anyio

from lendflow.core.businessdate import today
from lendflow.core.config import Settings, get_settings

log = logging.getLogger(__name__)


class ObjectStore(ABC):
    @abstractmethod
    async def put(self, object_path: str, content: bytes, content_type: str) -> str: ...

    @abstractmethod
    async def get(self, object_path: str) -> bytes: ...

    @abstractmethod
    async def presigned_url(self, object_path: str, minutes: int) -> str: ...

    @abstractmethod
    async def delete_all(self) -> None: ...


def _signing_key(settings: Settings) -> bytes:
    """A key derived from the app secret, distinct from the JWT key by domain separation."""
    return hashlib.sha256(b"lendflow-file-url|" + settings.resolved_jwt_secret().encode()).digest()


def sign_path(object_path: str, expires_epoch: int, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    mac = hmac.new(
        _signing_key(settings), f"{object_path}:{expires_epoch}".encode(), hashlib.sha256
    )
    return mac.hexdigest()


def verify_signature(
    object_path: str,
    expires_epoch: int,
    signature: str,
    now_epoch: int,
    settings: Settings | None = None,
) -> bool:
    settings = settings or get_settings()
    if now_epoch > expires_epoch:
        return False
    expected = sign_path(object_path, expires_epoch, settings)
    return hmac.compare_digest(expected, signature)


class LocalObjectStore(ObjectStore):
    def __init__(self, settings: Settings) -> None:
        self._root = Path(settings.storage_dir).resolve()
        self._settings = settings

    def _full(self, object_path: str) -> Path:
        # Prevent path traversal: the resolved path must stay inside the storage root.
        full = (self._root / object_path).resolve()
        if not full.is_relative_to(self._root):
            raise ValueError("object path escapes storage root")
        return full

    async def put(self, object_path: str, content: bytes, content_type: str) -> str:
        full = self._full(object_path)

        def _write() -> None:
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(content)

        await anyio.to_thread.run_sync(_write)
        return object_path

    async def get(self, object_path: str) -> bytes:
        full = self._full(object_path)
        return await anyio.to_thread.run_sync(full.read_bytes)

    async def presigned_url(self, object_path: str, minutes: int) -> str:
        # A signed, time-boxed app URL. `today()` keeps expiry on the business clock.
        from datetime import datetime, time

        expires = int(datetime.combine(today(), time.max).timestamp()) + minutes * 60
        signature = sign_path(object_path, expires, self._settings)
        return f"/api/files/{object_path}?exp={expires}&sig={signature}"

    async def delete_all(self) -> None:
        def _wipe() -> None:
            if not self._root.exists():
                return
            for child in sorted(self._root.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink()
                elif child.is_dir():
                    child.rmdir()

        await anyio.to_thread.run_sync(_wipe)


class S3ObjectStore(ObjectStore):
    def __init__(self, settings: Settings) -> None:
        import boto3

        self._settings = settings
        self._bucket = settings.storage_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint,
            aws_access_key_id=settings.storage_access_key.get_secret_value() or None,
            aws_secret_access_key=settings.storage_secret_key.get_secret_value() or None,
            region_name=settings.storage_region,
        )
        self._public_client = boto3.client(
            "s3",
            endpoint_url=settings.storage_public_endpoint,
            aws_access_key_id=settings.storage_access_key.get_secret_value() or None,
            aws_secret_access_key=settings.storage_secret_key.get_secret_value() or None,
            region_name=settings.storage_region,
        )

    async def put(self, object_path: str, content: bytes, content_type: str) -> str:
        await anyio.to_thread.run_sync(
            lambda: self._client.put_object(
                Bucket=self._bucket, Key=object_path, Body=content, ContentType=content_type
            )
        )
        return object_path

    async def get(self, object_path: str) -> bytes:
        def _read() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=object_path)
            return response["Body"].read()

        return await anyio.to_thread.run_sync(_read)

    async def presigned_url(self, object_path: str, minutes: int) -> str:
        # Signed with the browser-reachable endpoint; a link signed for the container network is
        # useless outside it.
        return await anyio.to_thread.run_sync(
            lambda: self._public_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._bucket, "Key": object_path},
                ExpiresIn=minutes * 60,
            )
        )

    async def delete_all(self) -> None:
        def _wipe() -> None:
            paginator = self._client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self._bucket):
                keys = [{"Key": obj["Key"]} for obj in page.get("Contents", [])]
                if keys:
                    self._client.delete_objects(Bucket=self._bucket, Delete={"Objects": keys})

        await anyio.to_thread.run_sync(_wipe)


_store: ObjectStore | None = None


def get_object_store() -> ObjectStore:
    global _store
    if _store is None:
        settings = get_settings()
        if settings.storage_mode == "s3":
            _store = S3ObjectStore(settings)
        else:
            _store = LocalObjectStore(settings)
        log.info("object storage: %s", settings.storage_mode)
    return _store


def _reset_store_for_tests() -> None:
    global _store
    _store = None
