import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Any
import uuid

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings


class StorageClient:
    def __init__(
        self,
        *,
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        bucket_name: str | None = None,
        region_name: str | None = None,
    ) -> None:
        self.endpoint_url = (
            endpoint_url if endpoint_url is not None else settings.S3_ENDPOINT_URL
        ) or None
        self.access_key_id = (
            access_key_id if access_key_id is not None else settings.S3_ACCESS_KEY_ID
        )
        self.secret_access_key = (
            secret_access_key
            if secret_access_key is not None
            else settings.S3_SECRET_ACCESS_KEY
        )
        self.bucket_name = (
            bucket_name if bucket_name is not None else settings.S3_BUCKET_NAME
        )
        self.region_name = (
            region_name if region_name is not None else settings.S3_REGION
        )
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            addressing_style = "path" if self.endpoint_url else "virtual"
            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                region_name=self.region_name,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": addressing_style},
                ),
            )
        return self._client

    def _ensure_bucket_sync(self) -> None:
        client = self._get_client()
        try:
            client.head_bucket(Bucket=self.bucket_name)
        except ClientError:
            create_kwargs: dict[str, Any] = {"Bucket": self.bucket_name}
            if self.region_name and self.region_name != "us-east-1":
                create_kwargs["CreateBucketConfiguration"] = {
                    "LocationConstraint": self.region_name
                }
            client.create_bucket(**create_kwargs)

    async def ensure_bucket_exists(self) -> None:
        await asyncio.to_thread(self._ensure_bucket_sync)

    def _upload_bytes_sync(self, key: str, data: bytes, content_type: str) -> str:
        client = self._get_client()
        client.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    async def upload_bytes(
        self, key: str, data: bytes, content_type: str = "image/jpeg"
    ) -> str:
        return await asyncio.to_thread(self._upload_bytes_sync, key, data, content_type)

    def _delete_object_sync(self, key: str) -> None:
        client = self._get_client()
        client.delete_object(Bucket=self.bucket_name, Key=key)

    async def delete_object(self, key: str) -> None:
        await asyncio.to_thread(self._delete_object_sync, key)

    def _delete_objects_sync(self, keys: list[str]) -> None:
        if not keys:
            return
        client = self._get_client()
        for start in range(0, len(keys), 1000):
            batch = [{"Key": key} for key in keys[start : start + 1000]]
            client.delete_objects(
                Bucket=self.bucket_name,
                Delete={"Objects": batch, "Quiet": True},
            )

    async def delete_objects(self, keys: list[str]) -> None:
        await asyncio.to_thread(self._delete_objects_sync, keys)

    def _generate_presigned_url_sync(self, key: str, expires_in: int) -> str:
        client = self._get_client()
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket_name, "Key": key},
            ExpiresIn=expires_in,
        )

    async def generate_presigned_url(self, key: str, expires_in: int = 3600) -> str:
        return await asyncio.to_thread(
            self._generate_presigned_url_sync, key, expires_in
        )

    @staticmethod
    def build_selfie_key(
        company_id: uuid.UUID, user_id: uuid.UUID, filename: str = "selfie.jpg"
    ) -> str:
        ext = Path(filename).suffix.lower() or ".jpg"
        return f"{company_id}/selfies/{user_id}/{uuid.uuid4().hex}{ext}"


@lru_cache
def get_storage_client() -> StorageClient:
    return StorageClient()


storage_client = get_storage_client()
