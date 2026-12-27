"""Document storage abstraction supporting Local Disk (default) and Amazon S3."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned or "document.txt"


class StorageBackend(Protocol):
    def save(self, user_id: int, file_hash: str, filename: str, data: bytes, content_type: str) -> str: ...
    def delete(self, storage_key: str) -> None: ...


class LocalStorage:
    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def save(self, user_id: int, file_hash: str, filename: str, data: bytes, content_type: str) -> str:
        rel_key = f"user_{user_id}/{file_hash[:12]}_{_safe_filename(filename)}"
        target = self.root_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return rel_key

    def delete(self, storage_key: str) -> None:
        target = self.root_dir / storage_key
        if target.exists():
            target.unlink()


class S3Storage:
    """Amazon S3 object storage (activated when STORAGE_BACKEND=s3 and boto3 is installed)."""

    def __init__(self, bucket: str, region: str) -> None:
        import boto3  # type: ignore

        if not bucket:
            raise ValueError("S3_BUCKET must be configured when STORAGE_BACKEND=s3.")
        self.bucket = bucket
        self.client = boto3.client("s3", region_name=region)

    def save(self, user_id: int, file_hash: str, filename: str, data: bytes, content_type: str) -> str:
        key = f"specsense/user_{user_id}/{file_hash[:12]}_{_safe_filename(filename)}"
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type or "application/octet-stream",
        )
        return key

    def delete(self, storage_key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=storage_key)


def build_storage(backend: str, upload_dir: Path, s3_bucket: str, s3_region: str) -> StorageBackend:
    if backend == "s3":
        return S3Storage(bucket=s3_bucket, region=s3_region)
    return LocalStorage(root_dir=upload_dir)
