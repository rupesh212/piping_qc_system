"""Pluggable file storage abstraction (local disk default, optional S3 backend)."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from app.config import settings


class StorageBackend(ABC):
    name: str = "base"

    @abstractmethod
    def save_bytes(self, key: str, data: bytes, content_type: Optional[str] = None) -> str:
        """Persist bytes under `key` and return the stored path/URI."""

    @abstractmethod
    def read_bytes(self, key: str) -> bytes:
        """Read bytes for `key`."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Remove `key` if it exists."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if `key` exists in storage."""


class LocalStorageBackend(StorageBackend):
    name = "local"

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = Path(base_dir or settings.UPLOAD_DIR).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe(self, key: str) -> Path:
        candidate = (self.base_dir / key.lstrip("/")).resolve()
        if not candidate.is_relative_to(self.base_dir):
            raise ValueError(f"Unsafe storage key outside upload root: {key}")
        return candidate

    def save_bytes(self, key: str, data: bytes, content_type: Optional[str] = None) -> str:
        target = self._resolve_safe(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)

    def read_bytes(self, key: str) -> bytes:
        return self._resolve_safe(key).read_bytes()

    def delete(self, key: str) -> None:
        target = self._resolve_safe(key)
        if target.is_file():
            target.unlink()

    def exists(self, key: str) -> bool:
        return self._resolve_safe(key).is_file()


class S3StorageBackend(StorageBackend):
    name = "s3"

    def __init__(self, bucket: Optional[str] = None, region: Optional[str] = None):
        self.bucket = bucket or settings.S3_BUCKET
        self.region = region or settings.S3_REGION
        if not self.bucket:
            raise ValueError("S3_BUCKET must be set when STORAGE_BACKEND=s3")

    def _client(self):
        import boto3  # Lazy import so local deployments do not require boto3

        return boto3.client("s3", region_name=self.region)

    def save_bytes(self, key: str, data: bytes, content_type: Optional[str] = None) -> str:
        extra = {"ContentType": content_type} if content_type else {}
        self._client().put_object(Bucket=self.bucket, Key=key, Body=data, **extra)
        return f"s3://{self.bucket}/{key}"

    def read_bytes(self, key: str) -> bytes:
        resp = self._client().get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def delete(self, key: str) -> None:
        self._client().delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        try:
            self._client().head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False


def get_storage_backend(backend_name: Optional[str] = None) -> StorageBackend:
    name = (backend_name or settings.STORAGE_BACKEND or "local").strip().lower()
    if name == "local":
        return LocalStorageBackend()
    if name == "s3":
        return S3StorageBackend()
    raise ValueError(f"Unsupported storage backend: '{name}'")
