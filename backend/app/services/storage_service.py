"""
backend/app/services/storage_service.py

Persistent S3 storage for PDF reports on ephemeral container hosts (Render).

Design philosophy (mirrored from VoiceForge):
  S3 is additive, never a hard dependency.  If S3 is not configured or
  upload fails, the app continues serving from local disk — zero downtime,
  zero broken local environments, zero broken CI/CD or pytest runs.
"""

import logging
import os
import re
from pathlib import Path
from typing import List, Optional

import boto3
from boto3.exceptions import S3UploadFailedError
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level constants drawn from Settings
# ---------------------------------------------------------------------------
_BUCKET = settings.S3_BUCKET_NAME
_REGION = settings.AWS_REGION
_EXPIRY = settings.S3_PRESIGN_EXPIRY


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _strip_expect_header(request, **kwargs):
    """Avoid 100-continue stalls on PutObject/UploadPart across proxies and Windows TLS sockets."""
    request.headers.pop("Expect", None)


def _client():
    """Build a boto3 S3 client with regional endpoint & SigV4 to avoid 307 CORS blocks."""
    kwargs = {
        "region_name": _REGION,
        "endpoint_url": f"https://s3.{_REGION}.amazonaws.com",
        "config": Config(
            signature_version="s3v4",
            connect_timeout=10,
            read_timeout=30,
        ),
    }
    if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
        kwargs.update(
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        )
    client = boto3.client("s3", **kwargs)
    client.meta.events.register("before-send.s3.PutObject", _strip_expect_header)
    client.meta.events.register("before-send.s3.UploadPart", _strip_expect_header)
    return client


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_s3_configured() -> bool:
    """Returns True only if S3_BUCKET_NAME is set in environment."""
    return bool(_BUCKET)


def upload_pdf(local_path: str, s3_key: Optional[str] = None) -> Optional[str]:
    """Upload a PDF to S3 under ``pdfs/<filename>``.

    Args:
        local_path: Path to the locally generated PDF file.
        s3_key:     Custom destination key inside the bucket.
                    Defaults to ``pdfs/<filename>``.

    Returns:
        S3 URI (``s3://bucket/key``) on success, ``None`` on any failure.
    """
    if not is_s3_configured():
        logger.debug("S3 not configured — skipping upload for %s", local_path)
        return None

    path = Path(local_path)
    key = s3_key or f"pdfs/{path.name}"

    try:
        _client().upload_file(str(path), _BUCKET, key)
        s3_uri = f"s3://{_BUCKET}/{key}"
        logger.info("Uploaded %s → %s", path.name, s3_uri)
        return s3_uri

    except NoCredentialsError:
        logger.warning("S3 upload skipped — no AWS credentials found")
    except (BotoCoreError, ClientError, S3UploadFailedError) as exc:
        logger.warning("S3 upload failed for %s: %s", local_path, exc)

    return None


def get_presigned_url(
    s3_key: str,
    expiry: int = _EXPIRY,
    check_exists: bool = True,
) -> Optional[str]:
    """Generate a temporary download URL for an S3 object.

    Args:
        s3_key:       Object key inside the bucket (e.g. ``pdfs/report.pdf``).
        expiry:       URL lifetime in seconds (default from ``S3_PRESIGN_EXPIRY``).
        check_exists: Verify object exists in S3 via ``head_object`` before signing
                      so missing keys fall back cleanly to local disk.

    Returns:
        HTTPS presigned URL, or ``None`` if missing or generation fails.
    """
    if not is_s3_configured():
        return None

    try:
        client = _client()
        if check_exists:
            client.head_object(Bucket=_BUCKET, Key=s3_key)

        raw_name = Path(s3_key).name
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", raw_name) or "report.pdf"
        url = client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": _BUCKET,
                "Key": s3_key,
                "ResponseContentDisposition": f'attachment; filename="{safe_name}"',
                "ResponseContentType": "application/pdf",
            },
            ExpiresIn=expiry,
        )
        return url

    except (BotoCoreError, ClientError, NoCredentialsError) as exc:
        logger.warning("Could not generate presigned URL for %s: %s", s3_key, exc)
        return None


def upload_and_get_presigned_url(local_path: str) -> dict:
    """Convenience wrapper: upload a PDF and return its S3 URI + presigned URL.

    Always returns a dict — callers can safely ignore S3 fields if ``None``.
    """
    s3_uri = upload_pdf(local_path)
    if not s3_uri:
        return {"s3_uri": None, "presigned_url": None}

    path = Path(local_path)
    key = f"pdfs/{path.name}"
    presigned = get_presigned_url(key, check_exists=False)

    return {"s3_uri": s3_uri, "presigned_url": presigned}


def delete_pdf(s3_key: str) -> bool:
    """Delete a PDF object from S3 if configured. Never raises on failure."""
    if not is_s3_configured() or not s3_key:
        return False

    try:
        _client().delete_object(Bucket=_BUCKET, Key=s3_key)
        logger.info("Deleted S3 object %s", s3_key)
        return True
    except (BotoCoreError, ClientError, NoCredentialsError) as exc:
        logger.warning("S3 delete failed for %s: %s", s3_key, exc)
        return False


def local_pdf_candidates(safe_filename: str) -> List[str]:
    """Return ordered candidate local disk paths for a sanitized PDF filename."""
    raw = (safe_filename or "").strip()
    if (
        not raw
        or raw in (".", "..")
        or "/" in raw
        or "\\" in raw
        or ".." in raw
        or "\x00" in raw
        or not raw.lower().endswith(".pdf")
    ):
        return []
    safe = raw
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return [
        os.path.join("data", safe),
        os.path.join("arxiv-gpt", "data", safe),
        os.path.join("arxiv-gpt", "backend", "data", safe),
        os.path.join(base_dir, "data", safe),
        os.path.join(os.path.dirname(base_dir), "data", safe),
    ]


def find_local_pdf_path(safe_filename: str) -> Optional[str]:
    """Return the first existing regular file path inside a local data directory."""
    for candidate in local_pdf_candidates(safe_filename):
        data_dir = os.path.realpath(os.path.dirname(candidate))
        resolved = os.path.realpath(candidate)
        if resolved.startswith(data_dir + os.sep) and os.path.isfile(resolved):
            return candidate
    return None


def delete_local_pdf(filename: str) -> bool:
    """Delete a generated PDF report from local data directories if present."""
    deleted_any = False
    for candidate in dict.fromkeys(os.path.abspath(p) for p in local_pdf_candidates(filename)):
        data_dir = os.path.realpath(os.path.dirname(candidate))
        resolved = os.path.realpath(candidate)
        if resolved.startswith(data_dir + os.sep) and os.path.isfile(resolved):
            try:
                os.remove(resolved)
                logger.info("Deleted local PDF report %s", candidate)
                deleted_any = True
            except OSError as exc:
                logger.warning("Failed to delete local PDF %s: %s", candidate, exc)
    return deleted_any
