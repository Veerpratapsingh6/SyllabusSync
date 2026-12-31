"""Private Cloudflare R2 (S3v4) object storage adapter with local dev fallback."""

import contextlib
import shutil
from pathlib import Path

import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError

from app.config import get_settings
from app.core.exceptions import AppError


def is_r2_configured() -> bool:
    s = get_settings()
    return bool(s.s3_endpoint and s.s3_bucket and s.s3_access_key_id and s.s3_secret_access_key)


def _get_s3_client():  # type: ignore[no-untyped-def]
    s = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=s.s3_endpoint,
        aws_access_key_id=s.s3_access_key_id,
        aws_secret_access_key=s.s3_secret_access_key,
        region_name=s.s3_region or "auto",
        config=BotoConfig(
            signature_version="s3v4",
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            s3={"addressing_style": "virtual"},
        ),
    )


def _local_path_for_key(storage_key: str) -> Path:
    root = Path(get_settings().local_storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / storage_key).resolve()
    if root not in target.parents and target != root:
        raise AppError(code="INVALID_STORAGE_KEY", message="Invalid object key.", status_code=400)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def get_storage_mode() -> str:
    return "r2" if is_r2_configured() else "local_dev"


def create_presigned_put_url(
    *, storage_key: str, content_type: str, content_length: int
) -> tuple[str, dict[str, str]]:
    """Return presigned R2 PUT URL and required headers; raises cleanly if R2 unconfigured."""
    s = get_settings()
    if not is_r2_configured():
        raise AppError(
            code="R2_NOT_CONFIGURED",
            message=(
                "Cloudflare R2 credentials are not configured. "
                "Use the direct upload endpoint in local development."
            ),
            status_code=503,
        )
    client = _get_s3_client()
    url = client.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": s.s3_bucket,
            "Key": storage_key,
            "ContentType": content_type,
            "ContentLength": content_length,
        },
        ExpiresIn=s.presigned_url_expire_seconds,
    )
    return url, {"Content-Type": content_type}


def create_presigned_get_url(*, storage_key: str, download_filename: str) -> str | None:
    """Return short-lived signed download URL for R2 objects (None in local_dev mode)."""
    if not is_r2_configured():
        return None
    s = get_settings()
    client = _get_s3_client()
    return str(
        client.generate_presigned_url(
            ClientMethod="get_object",
            Params={
                "Bucket": s.s3_bucket,
                "Key": storage_key,
                "ResponseContentDisposition": f'attachment; filename="{download_filename}"',
            },
            ExpiresIn=s.presigned_url_expire_seconds,
        )
    )


def object_exists(storage_key: str) -> bool:
    if is_r2_configured():
        s = get_settings()
        try:
            _get_s3_client().head_object(Bucket=s.s3_bucket, Key=storage_key)
            return True
        except ClientError:
            return False
    return _local_path_for_key(storage_key).exists()


def put_file(*, storage_key: str, local_file: Path, content_type: str) -> None:
    if is_r2_configured():
        s = get_settings()
        _get_s3_client().upload_file(
            Filename=str(local_file),
            Bucket=s.s3_bucket,
            Key=storage_key,
            ExtraArgs={"ContentType": content_type},
        )
        return
    dest = _local_path_for_key(storage_key)
    shutil.copyfile(local_file, dest)


def put_bytes(*, storage_key: str, data: bytes, content_type: str) -> None:
    if is_r2_configured():
        s = get_settings()
        _get_s3_client().put_object(
            Bucket=s.s3_bucket,
            Key=storage_key,
            Body=data,
            ContentType=content_type,
        )
        return
    dest = _local_path_for_key(storage_key)
    dest.write_bytes(data)


def download_to_file(*, storage_key: str, dest_path: Path) -> None:
    if is_r2_configured():
        s = get_settings()
        try:
            _get_s3_client().download_file(s.s3_bucket, storage_key, str(dest_path))
            return
        except ClientError as exc:
            raise AppError(
                code="STORAGE_OBJECT_MISSING",
                message="Uploaded file could not be retrieved from storage.",
                status_code=404,
            ) from exc
    src = _local_path_for_key(storage_key)
    if not src.exists():
        raise AppError(
            code="STORAGE_OBJECT_MISSING",
            message="Uploaded file could not be retrieved from local storage.",
            status_code=404,
        )
    shutil.copyfile(src, dest_path)


def delete_object(storage_key: str) -> None:
    if is_r2_configured():
        s = get_settings()
        with contextlib.suppress(ClientError):
            _get_s3_client().delete_object(Bucket=s.s3_bucket, Key=storage_key)
        return
    path = _local_path_for_key(storage_key)
    if path.exists():
        path.unlink()
