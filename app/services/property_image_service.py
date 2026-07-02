from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Sequence

from fastapi import UploadFile

from app.core.config import settings
from app.services.r2_storage_service import (
    R2StorageError,
    convert_upload_file_to_webp,
    public_url_for_key,
    upload_webp_bytes_to_r2,
)


def _has_real_upload(file: UploadFile | None) -> bool:
    return bool(file and file.filename and str(file.filename).strip())


def _clean_path_part(value: str, *, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(value or "").strip()).strip("-").lower()
    return cleaned or fallback


def property_image_path_prefix() -> str:
    configured = str(os.getenv("R2_PROPERTY_IMAGE_PATH_PREFIX") or settings.R2_PATH_PREFIX or "").strip().strip("/")
    if configured and configured != "properties":
        return configured
    return "bro_dewata"


def property_image_r2_key(*, property_slug: str, position: int) -> str:
    if position < 1:
        raise R2StorageError("Image position must start from 1")
    prefix = property_image_path_prefix()
    slug = _clean_path_part(property_slug, fallback="property")
    return f"{prefix}/{slug}/{position}.webp"


async def upload_property_image(
    file: UploadFile | None,
    *,
    property_slug: str,
    position: int,
) -> dict[str, Any] | None:
    if not _has_real_upload(file):
        return None

    webp_bytes, width, height = await convert_upload_file_to_webp(file)  # type: ignore[arg-type]
    key = property_image_r2_key(property_slug=property_slug, position=position)
    url = await asyncio.to_thread(upload_webp_bytes_to_r2, webp_bytes=webp_bytes, key=key)
    return {
        "url": url,
        "r2_key": key,
        "position": position,
        "width": width,
        "height": height,
        "size_bytes": len(webp_bytes),
        "mime_type": "image/webp",
        "source": "manual_upload",
    }


async def upload_property_images(
    files: Sequence[UploadFile] | None,
    *,
    property_slug: str,
    start_position: int = 1,
    max_files: int = 12,
) -> list[dict[str, Any]]:
    real_files = [file for file in files or [] if _has_real_upload(file)]
    if not real_files:
        return []
    if len(real_files) > max_files:
        raise R2StorageError(f"Too many property images uploaded: {len(real_files)} > {max_files}")

    uploaded: list[dict[str, Any]] = []
    for offset, file in enumerate(real_files):
        result = await upload_property_image(
            file,
            property_slug=property_slug,
            position=start_position + offset,
        )
        if result:
            uploaded.append(result)
    return uploaded


def property_image_public_url(*, property_slug: str, position: int) -> str:
    return public_url_for_key(property_image_r2_key(property_slug=property_slug, position=position))
