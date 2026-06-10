from __future__ import annotations

import asyncio
import io
import logging
from typing import Any, Optional

import aiohttp
import boto3
from PIL import Image

from scripts.fill_property_images_from_google_maps import (
    env_first,
    property_name,
    safe_slug,
    s3_config,
    s3_public_url,
)

logger = logging.getLogger("property_image_safe_upload")

DEFAULT_MAX_DOWNLOAD_MB = 8
DEFAULT_MAX_PIXELS = 24_000_000


def max_download_bytes(max_download_mb: float | None = None) -> int:
    value = max_download_mb
    if value is None:
        try:
            value = float(env_first("IMAGE_MAX_DOWNLOAD_MB", default=str(DEFAULT_MAX_DOWNLOAD_MB)))
        except Exception:
            value = DEFAULT_MAX_DOWNLOAD_MB
    return int(max(1, float(value)) * 1024 * 1024)


def max_image_pixels() -> int:
    try:
        return int(env_first("IMAGE_MAX_PIXELS", default=str(DEFAULT_MAX_PIXELS)))
    except Exception:
        return DEFAULT_MAX_PIXELS


async def download_with_size_limit(session: aiohttp.ClientSession, url: str, limit_bytes: int) -> bytes | None:
    async with session.get(url, timeout=45) as response:
        if response.status != 200:
            logger.warning("Download failed HTTP %s: %s", response.status, url)
            return None

        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > limit_bytes:
                    logger.warning(
                        "Skipping too-large image by Content-Length: %.2f MB > %.2f MB",
                        int(content_length) / 1024 / 1024,
                        limit_bytes / 1024 / 1024,
                    )
                    return None
            except Exception:
                pass

        chunks: list[bytes] = []
        total = 0
        async for chunk in response.content.iter_chunked(128 * 1024):
            total += len(chunk)
            if total > limit_bytes:
                logger.warning(
                    "Skipping too-large image while streaming: %.2f MB > %.2f MB",
                    total / 1024 / 1024,
                    limit_bytes / 1024 / 1024,
                )
                return None
            chunks.append(chunk)
        return b"".join(chunks)


def process_to_webp_safe(image_bytes: bytes, quality: int = 80) -> bytes | None:
    img = Image.open(io.BytesIO(image_bytes))
    width, height = img.size
    pixels = width * height
    max_pixels = max_image_pixels()
    if pixels > max_pixels:
        logger.warning(
            "Skipping too-large image dimensions: %sx%s = %.2f MP > %.2f MP",
            width,
            height,
            pixels / 1_000_000,
            max_pixels / 1_000_000,
        )
        return None
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")
    output = io.BytesIO()
    img.save(output, "WEBP", quality=quality)
    return output.getvalue()


async def download_upload_image_safe(
    session: aiohttp.ClientSession,
    s3_client,
    url: str,
    key: str,
    bucket: str,
    region: str,
    *,
    max_download_mb: float | None = None,
) -> Optional[str]:
    try:
        limit_bytes = max_download_bytes(max_download_mb)
        raw = await download_with_size_limit(session, url, limit_bytes)
        if not raw:
            return None

        loop = asyncio.get_running_loop()
        webp_bytes = await loop.run_in_executor(None, process_to_webp_safe, raw)
        if not webp_bytes:
            return None

        await loop.run_in_executor(
            None,
            lambda: s3_client.put_object(Bucket=bucket, Key=key, Body=webp_bytes, ContentType="image/webp"),
        )
        return s3_public_url(bucket, region, key)
    except Exception as exc:
        logger.warning("Image download/upload failed for %s: %s", key, exc)
        return None


async def upload_photos_to_s3(
    doc: dict[str, Any],
    urls: list[str],
    max_photos: int,
    source_mode: str,
    *,
    max_download_mb: float | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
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
        # Try more candidate URLs than max_photos because some may be skipped as too large.
        for url in urls:
            if len(image_urls) >= max_photos:
                break
            index = len(image_urls) + 1
            key = f"{cfg['prefix']}/{slug}_{index}.webp".replace("//", "/")
            uploaded = await download_upload_image_safe(
                session,
                s3_client,
                url,
                key,
                cfg["bucket"],
                cfg["region"],
                max_download_mb=max_download_mb,
            )
            if uploaded:
                image_urls.append(uploaded)

    attributions = [
        {
            "image_url": image_url,
            "source_mode": source_mode,
            "provider": "google_maps",
        }
        for image_url in image_urls
    ]
    return image_urls, attributions
