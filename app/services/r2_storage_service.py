from __future__ import annotations

import asyncio
import io
import re
import uuid
from dataclasses import asdict, dataclass
from typing import Any, Sequence
from urllib.parse import urlparse

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.config import settings

try:
    import boto3
except ImportError:  # pragma: no cover - production dependency is declared in requirements.txt
    boto3 = None  # type: ignore[assignment]


DEFAULT_MAX_SOURCE_IMAGE_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_WEBP_IMAGE_BYTES = 2 * 1024 * 1024
DEFAULT_CACHE_CONTROL = "public, max-age=31536000, immutable"


class R2StorageError(RuntimeError):
    """Raised when Cloudflare R2 storage is not configured or upload/delete fails."""


@dataclass(frozen=True)
class R2UploadResult:
    url: str
    r2_key: str
    filename: str
    image_type: str
    width: int
    height: int
    size_bytes: int
    mime_type: str = "image/webp"
    provider: str = "cloudflare_r2"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class R2DeleteResult:
    requested: int
    deleted: int
    keys: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean_path_part(value: str, *, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(value or "").strip()).strip("-").lower()
    return cleaned or fallback


def _strip_slashes(value: str) -> str:
    return str(value or "").strip().strip("/")


def r2_missing_config() -> list[str]:
    required = {
        "R2_ACCOUNT_ID": settings.R2_ACCOUNT_ID,
        "R2_ACCESS_KEY_ID": settings.R2_ACCESS_KEY_ID,
        "R2_SECRET_ACCESS_KEY": settings.R2_SECRET_ACCESS_KEY,
        "R2_BUCKET": settings.R2_BUCKET,
        "R2_PUBLIC_BASE_URL": settings.R2_PUBLIC_BASE_URL,
    }
    return [name for name, value in required.items() if not str(value or "").strip()]


def r2_is_configured() -> bool:
    return not r2_missing_config() and boto3 is not None


def ensure_r2_configured() -> None:
    missing = r2_missing_config()
    if missing:
        raise R2StorageError("Missing required R2 env vars: " + ", ".join(missing))
    if boto3 is None:
        raise R2StorageError("boto3 is not installed. Install dependencies from requirements.txt")


def create_r2_client() -> Any:
    ensure_r2_configured()
    endpoint_url = f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
    return boto3.client(  # type: ignore[union-attr]
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=settings.R2_ACCESS_KEY_ID,
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def build_r2_key(*, prefix: str, owner_slug: str, image_type: str, suffix: str | None = None) -> str:
    safe_prefix = _strip_slashes(prefix)
    safe_owner = _clean_path_part(owner_slug, fallback="unit")
    safe_type = _clean_path_part(image_type, fallback="image")
    unique_suffix = suffix or uuid.uuid4().hex[:10]
    filename = f"{safe_type}-{unique_suffix}.webp"
    return "/".join(part for part in [safe_prefix, safe_owner, filename] if part).replace("//", "/")


def public_url_for_key(key: str) -> str:
    base_url = str(settings.R2_PUBLIC_BASE_URL or "").rstrip("/")
    if not base_url:
        raise R2StorageError("R2_PUBLIC_BASE_URL is not configured")
    return f"{base_url}/{_strip_slashes(key)}"


def r2_key_from_public_url(url: str | None) -> str | None:
    value = str(url or "").strip()
    if not value:
        return None

    base_url = str(settings.R2_PUBLIC_BASE_URL or "").rstrip("/")
    if base_url and value.startswith(base_url + "/"):
        return _strip_slashes(value[len(base_url):])

    parsed = urlparse(value)
    if base_url:
        base_host = urlparse(base_url).netloc
        if parsed.netloc and parsed.netloc == base_host:
            return _strip_slashes(parsed.path)

    return None


def _convert_image_to_webp(
    source_bytes: bytes,
    *,
    max_dimension: int,
    quality: int,
    max_output_bytes: int,
) -> tuple[bytes, int, int]:
    try:
        with Image.open(io.BytesIO(source_bytes)) as img:
            img.load()

            if img.mode in ("RGBA", "LA"):
                background = Image.new("RGB", img.size, (255, 255, 255))
                alpha = img.getchannel("A") if "A" in img.getbands() else None
                background.paste(img.convert("RGBA"), mask=alpha)
                img = background
            elif img.mode == "P":
                img = img.convert("RGBA")
                background = Image.new("RGB", img.size, (255, 255, 255))
                background.paste(img, mask=img.getchannel("A") if "A" in img.getbands() else None)
                img = background
            else:
                img = img.convert("RGB")

            if max(img.size) > max_dimension:
                img.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)

            output = io.BytesIO()
            img.save(output, "WEBP", quality=quality, method=6)
            webp_bytes = output.getvalue()
            if len(webp_bytes) > max_output_bytes:
                raise R2StorageError(
                    f"Converted WebP is too large: {len(webp_bytes)} bytes > {max_output_bytes} bytes"
                )
            return webp_bytes, img.width, img.height
    except UnidentifiedImageError as exc:
        raise R2StorageError("Uploaded file is not a valid image") from exc


async def convert_upload_file_to_webp(
    file: UploadFile,
    *,
    max_dimension: int | None = None,
    quality: int | None = None,
    max_source_bytes: int = DEFAULT_MAX_SOURCE_IMAGE_BYTES,
    max_output_bytes: int = DEFAULT_MAX_WEBP_IMAGE_BYTES,
) -> tuple[bytes, int, int]:
    source_bytes = await file.read()
    await file.seek(0)

    if not source_bytes:
        raise R2StorageError("Uploaded image is empty")
    if len(source_bytes) > max_source_bytes:
        raise R2StorageError(f"Uploaded image is too large: {len(source_bytes)} bytes > {max_source_bytes} bytes")

    return await asyncio.to_thread(
        _convert_image_to_webp,
        source_bytes,
        max_dimension=max_dimension or settings.MAX_IMAGE_DIMENSION,
        quality=quality or settings.WEBP_QUALITY,
        max_output_bytes=max_output_bytes,
    )


def upload_webp_bytes_to_r2(
    *,
    webp_bytes: bytes,
    key: str,
    content_type: str = "image/webp",
    cache_control: str = DEFAULT_CACHE_CONTROL,
) -> str:
    client = create_r2_client()
    client.put_object(
        Bucket=settings.R2_BUCKET,
        Key=key,
        Body=webp_bytes,
        ContentType=content_type,
        CacheControl=cache_control,
    )
    return public_url_for_key(key)


def delete_r2_object(key: str) -> None:
    clean_key = _strip_slashes(key)
    if not clean_key:
        return
    client = create_r2_client()
    client.delete_object(Bucket=settings.R2_BUCKET, Key=clean_key)


def delete_r2_objects(keys: Sequence[str] | None) -> R2DeleteResult:
    clean_keys: list[str] = []
    seen: set[str] = set()
    for key in keys or []:
        clean_key = _strip_slashes(key)
        if not clean_key or clean_key in seen:
            continue
        clean_keys.append(clean_key)
        seen.add(clean_key)

    if not clean_keys:
        return R2DeleteResult(requested=0, deleted=0, keys=[])

    client = create_r2_client()
    for index in range(0, len(clean_keys), 1000):
        chunk = clean_keys[index:index + 1000]
        client.delete_objects(
            Bucket=settings.R2_BUCKET,
            Delete={"Objects": [{"Key": key} for key in chunk], "Quiet": True},
        )
    return R2DeleteResult(requested=len(clean_keys), deleted=len(clean_keys), keys=clean_keys)


async def upload_file_to_r2(
    file: UploadFile,
    *,
    prefix: str,
    owner_slug: str,
    image_type: str,
    max_dimension: int | None = None,
    quality: int | None = None,
) -> R2UploadResult:
    webp_bytes, width, height = await convert_upload_file_to_webp(
        file,
        max_dimension=max_dimension,
        quality=quality,
    )
    key = build_r2_key(prefix=prefix, owner_slug=owner_slug, image_type=image_type)
    url = await asyncio.to_thread(upload_webp_bytes_to_r2, webp_bytes=webp_bytes, key=key)
    return R2UploadResult(
        url=url,
        r2_key=key,
        filename=key.rsplit("/", 1)[-1],
        image_type=_clean_path_part(image_type, fallback="image"),
        width=width,
        height=height,
        size_bytes=len(webp_bytes),
    )


def _has_real_upload(file: UploadFile | None) -> bool:
    return bool(file and file.filename and str(file.filename).strip())


async def upload_rental_unit_image(
    file: UploadFile | None,
    *,
    unit_slug: str,
    image_type: str,
) -> dict[str, Any] | None:
    """Upload one rental unit image to R2 and return serializable metadata."""
    if not _has_real_upload(file):
        return None

    result = await upload_file_to_r2(
        file,  # type: ignore[arg-type]
        prefix=settings.R2_RENTAL_UNIT_PATH_PREFIX or "units/rental",
        owner_slug=unit_slug,
        image_type=image_type,
    )
    return result.to_dict()


async def upload_rental_unit_images(
    files: Sequence[UploadFile] | None,
    *,
    unit_slug: str,
    image_type: str = "gallery",
    max_files: int = 8,
) -> list[dict[str, Any]]:
    """Upload multiple rental unit images to R2 and return serializable metadata."""
    real_files = [file for file in files or [] if _has_real_upload(file)]
    if not real_files:
        return []
    if len(real_files) > max_files:
        raise R2StorageError(f"Too many images uploaded: {len(real_files)} > {max_files}")

    uploaded: list[dict[str, Any]] = []
    for index, file in enumerate(real_files, start=1):
        result = await upload_file_to_r2(
            file,
            prefix=settings.R2_RENTAL_UNIT_PATH_PREFIX or "units/rental",
            owner_slug=unit_slug,
            image_type=f"{image_type}-{index}",
        )
        uploaded.append(result.to_dict())
    return uploaded
