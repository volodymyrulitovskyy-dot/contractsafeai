"""S3-compatible object storage client."""

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
import structlog

from app.core.config import get_settings

settings = get_settings()
logger = structlog.get_logger()

REDIS_FALLBACK_PREFIX = "redis://upload-cache/"
REDIS_FALLBACK_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 days


def get_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT_URL,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        region_name=settings.S3_REGION,
        config=Config(signature_version="s3v4"),
    )


def ensure_bucket_exists():
    client = get_s3_client()
    try:
        client.head_bucket(Bucket=settings.S3_BUCKET_NAME)
        return
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "")).strip()
        # Managed S3-compatible providers may deny head_bucket while allowing put_object.
        if code in {"403", "AccessDenied", "Forbidden", "AuthFailure"}:
            logger.warning(
                "Bucket check skipped due permission model",
                bucket=settings.S3_BUCKET_NAME,
                error_code=code,
            )
            return
        if code in {"404", "NoSuchBucket", "NotFound"}:
            try:
                client.create_bucket(Bucket=settings.S3_BUCKET_NAME)
                logger.info("Created missing bucket", bucket=settings.S3_BUCKET_NAME)
                return
            except ClientError as create_exc:
                logger.warning(
                    "Bucket create failed; continuing without proactive bucket check",
                    bucket=settings.S3_BUCKET_NAME,
                    error=str(create_exc),
                )
                return
        logger.warning(
            "Bucket check failed; continuing",
            bucket=settings.S3_BUCKET_NAME,
            error_code=code,
            error=str(exc),
        )
        return
    except Exception as exc:
        logger.warning("Bucket check failed unexpectedly; continuing", error=str(exc))
        return


def _fallback_cache_key(key: str) -> str:
    return f"upload_blob:{key}"


def upload_file(key: str, content: bytes, content_type: str = "application/pdf") -> str:
    client = get_s3_client()
    try:
        client.put_object(
            Bucket=settings.S3_BUCKET_NAME,
            Key=key,
            Body=content,
            ContentType=content_type,
        )
        return key
    except Exception as exc:
        # Fallback for environments where S3 calls are temporarily unavailable.
        from app.core.redis import redis_client_bytes

        cache_key = _fallback_cache_key(key)
        redis_client_bytes.setex(cache_key, REDIS_FALLBACK_TTL_SECONDS, content)
        logger.warning(
            "S3 upload failed, stored document in Redis fallback",
            key=key,
            cache_key=cache_key,
            error=str(exc),
        )
        return f"{REDIS_FALLBACK_PREFIX}{cache_key}"


def download_file(key: str) -> bytes:
    if key.startswith(REDIS_FALLBACK_PREFIX):
        from app.core.redis import redis_client_bytes

        cache_key = key[len(REDIS_FALLBACK_PREFIX):]
        value = redis_client_bytes.get(cache_key)
        if value is None:
            raise FileNotFoundError(f"Upload fallback content expired: {cache_key}")
        return value

    client = get_s3_client()
    response = client.get_object(Bucket=settings.S3_BUCKET_NAME, Key=key)
    return response["Body"].read()


def generate_presigned_url(key: str, expiration: int = 3600) -> str:
    client = get_s3_client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.S3_BUCKET_NAME, "Key": key},
        ExpiresIn=expiration,
    )
