from abc import ABC, abstractmethod
from pathlib import Path

import boto3


class StorageAdapter(ABC):
    @abstractmethod
    def upload(self, key: str, data: bytes, content_type: str = "application/pdf") -> None: ...

    @abstractmethod
    def download(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def delete_prefix(self, prefix: str) -> None: ...


class LocalStorageAdapter(StorageAdapter):
    def __init__(self, root: str = "./storage") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Storage key escapes the local root")
        return path

    def upload(self, key: str, data: bytes, content_type: str = "application/pdf") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def download(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()

    def delete_prefix(self, prefix: str) -> None:
        directory = self._path(prefix.rstrip("/"))
        if not directory.exists():
            return
        if not directory.is_dir():
            raise ValueError("Storage prefix does not identify a directory")
        for path in sorted(directory.rglob("*"), reverse=True):
            if path.is_file() or path.is_symlink():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        directory.rmdir()


class S3StorageAdapter(StorageAdapter):
    def __init__(self, bucket: str, region: str, access_key: str | None = None,
                 secret_key: str | None = None, endpoint_url: str | None = None) -> None:
        session_kwargs: dict[str, str] = {"region_name": region}
        if access_key and secret_key:
            session_kwargs.update(aws_access_key_id=access_key, aws_secret_access_key=secret_key)
        session = boto3.session.Session(**session_kwargs)
        self.client = session.client("s3", endpoint_url=endpoint_url)
        self.bucket = bucket

    def upload(self, key: str, data: bytes, content_type: str = "application/pdf") -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def download(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def delete_prefix(self, prefix: str) -> None:
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            objects = [{"Key": item["Key"]} for item in page.get("Contents", [])]
            if not objects:
                continue
            response = self.client.delete_objects(
                Bucket=self.bucket,
                Delete={"Objects": objects, "Quiet": True},
            )
            errors = response.get("Errors", [])
            if errors:
                raise RuntimeError(
                    f"Failed to delete {len(errors)} objects under storage prefix"
                )


def get_storage() -> StorageAdapter:
    from app.core.config import get_settings
    settings = get_settings()
    if settings.app_env == "local" and not settings.aws_access_key_id:
        return LocalStorageAdapter()
    return S3StorageAdapter(
        settings.s3_bucket_name,
        settings.aws_region,
        settings.aws_access_key_id,
        settings.aws_secret_access_key,
        settings.aws_endpoint_url,
    )
