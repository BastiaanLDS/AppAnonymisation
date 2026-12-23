import boto3

from app.core.settings import get_settings


def originals_client():
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name="us-east-1",
    )


def upload_original(storage_key: str, content: bytes, content_type: str) -> None:
    settings = get_settings()
    originals_client().put_object(
        Bucket=settings.s3_bucket_originals,
        Key=storage_key,
        Body=content,
        ContentType=content_type,
    )


def download_original(storage_key: str) -> bytes:
    settings = get_settings()
    response = originals_client().get_object(
        Bucket=settings.s3_bucket_originals,
        Key=storage_key,
    )
    return response["Body"].read()


def download_artifact(storage_key: str) -> bytes:
    settings = get_settings()
    response = originals_client().get_object(
        Bucket=settings.s3_bucket_artifacts,
        Key=storage_key,
    )
    return response["Body"].read()


def upload_artifact(storage_key: str, content: bytes, content_type: str) -> None:
    settings = get_settings()
    originals_client().put_object(
        Bucket=settings.s3_bucket_artifacts,
        Key=storage_key,
        Body=content,
        ContentType=content_type,
    )


def delete_original(storage_key: str) -> None:
    settings = get_settings()
    originals_client().delete_object(
        Bucket=settings.s3_bucket_originals,
        Key=storage_key,
    )


def upload_avatar(storage_key: str, content: bytes, content_type: str) -> None:
    settings = get_settings()
    originals_client().put_object(
        Bucket=settings.s3_bucket_avatars,
        Key=storage_key,
        Body=content,
        ContentType=content_type,
        CacheControl="private, no-store",
    )


def download_avatar(storage_key: str) -> bytes:
    settings = get_settings()
    response = originals_client().get_object(
        Bucket=settings.s3_bucket_avatars,
        Key=storage_key,
    )
    return response["Body"].read()


def delete_avatar(storage_key: str) -> None:
    settings = get_settings()
    originals_client().delete_object(
        Bucket=settings.s3_bucket_avatars,
        Key=storage_key,
    )
