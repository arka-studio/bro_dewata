"""Safe Google Maps image download, WebP conversion, and S3 upload helpers.

This module is used by the long-running image filler to avoid crashes caused by
very large Google Maps images. It skips oversized images and keeps trying later
candidate URLs until the requested number of photos has been uploaded.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import warnings
from typing import Any, Optional

import aiohttp
import boto3
from PIL import Image

from scripts.fill_property_images_from_google_maps import (
    env_first,
    property_name,
    s3_config,
    safe_slug,
    s3_public_url,
)

logger = logging.getLogger("property_image_filler")

GOOGLE_PHOTO_SIZE_PARAM = "s1600"
MAX_IMAGE_DOWNLOAD_BYTES = 12 * 1024 * 1024
MAX_IMAGE_PIXELS = 45_000_000


def safe_google_photo_url(url: str) -> str:
    """Request a bounded Google image size instead of the original full size."""
    if url.startswith("//"):
        url = "https:" + url
    if "googleusercontent.com" in url or "ggpht.com" in url:
        url = re.sub(r"=[^=]+$", f"={GOOGLE_PHOTO_SIZE_PARAM}", url)
    return url


def process_to_webp_safe(image_bytes: bytes, quality: int = 80) -> bytes:
    """Convert an image to WebP only when it is inside safe pixel limits."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(image_bytes)) as img:
            width, height = img.size
            pixel_count = width * height
            if pixel_count > MAX_IMAGE_PIXELS:
                raise ValueError(
                    "Skipping oversized image by pixel count: "
                    f"{width}x{height} ({pixel_count:,} pixels > {MAX_IMAGE_PIXELS:,})"
                )
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGB")
            output = io.BytesIO()
            img.save(output, "WEBP", quality=quality)
            return output.getvalue()


def content_length_from_headers(headers: Any) -> int | None:
    try:
        value = headers.get("Content-Length") or headers.get("content-length")
    except AttributeError:
        return None
    if not value:
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


async def download_upload_image_safe(
    session: aiohttp.ClientSession,
    s3_client,
    url: str,
    key: str,
    bucket: str,
    region: str,
) -> Optional[str]:
    url = safe_google_photo_url(url)
    try:
        async with session.get(url, timeout=45) as response:
            if response.status != 200:
                logger.warning("Download failed HTTP %s: %s", response.status, url)
                return None

            content_length = content_length_from_headers(response.headers)
            if content_length and content_length > MAX_IMAGE_DOWNLOAD_BYTES:
                logger.warning(
                    "Skipping oversized image by Content-Length (%s bytes > %s bytes): %s",
                    content_length,
                    MAX_IMAGE_DOWNLOAD_BYTES,
                    url,
                )
                return None

            raw = await response.read()
            if len(raw) > MAX_IMAGE_DOWNLOAD_BYTES:
                logger.warning(
                    "Skipping oversized image by downloaded size (%s bytes > %s bytes): %s",
                    len(raw),
                    MAX_IMAGE_DOWNLOAD_BYTES,
                    url,
                )
                return None

        loop = asyncio.get_running_loop()
        webp_bytes = await loop.run_in_executor(None, process_to_webp_safe, raw)
        await loop.run_in_executor(
            None,
            lambda: s3_client.put_object(Bucket=bucket, Key=key, Body=webp_bytes, ContentType="image/webp"),
        )
        return s3_public_url(bucket, region, key)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning, ValueError) as exc:
        logger.warning("Skipping oversized or invalid image for %s: %s", key, exc)
        return None
    except Exception as exc:
        logger.warning("Image download/upload failed for %s: %s", key, exc)
        return None


async def upload_photos_to_s3(
    doc: dict[str, Any],
    urls: list[str],
    max_photos: int,
    source_mode: str,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Upload up to max_photos successful images, skipping failed/oversized URLs."""
    cfg = s3_config()
    s3_client = boto3.client(
        "s3",
        aws_access_key_id=env_first("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=env_first("AWS_SECRET_ACCESS_KEY"),
        region_name=cfg["region"],
    )
    slug = safe_slug(str(doc.get("slug") or property_name(doc)))
    image_urls: list[str] = []

    async with aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as session:
        for url in urls:
            if len(image_urls) >= max_photos:
                break
            success_index = len(image_urls) + 1
            key = f"{cfg['prefix']}/{slug}_{success_index}.webp".replace("//", "/")
            image_url = await download_upload_image_safe(session, s3_client, url, key, cfg["bucket"], cfg["region"])
            if image_url:
                image_urls.append(image_url)

    attributions = [
        {
            "image_url": image_url,
            "source_mode": source_mode,
            "provider": "google_maps",
        }
        for image_url in image_urls
    ]
    return image_urls, attributions
