from __future__ import annotations

import asyncio
import io
import logging
import os
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import Any, Iterable

from PIL import Image, ImageOps, UnidentifiedImageError
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.core.database import get_collection
from app.services.r2_storage_service import (
    DEFAULT_CACHE_CONTROL,
    create_r2_client,
    public_url_for_key,
    r2_is_configured,
    r2_key_from_public_url,
)

logger = logging.getLogger(__name__)

IMAGE_VARIANT_JOB_COLLECTION = "image_variant_jobs"
HERO_VARIANT_WIDTHS = (480, 768, 1280)
GALLERY_VARIANT_WIDTHS = (320, 768, 1280)
MAX_JOB_ATTEMPTS = 3
RETRY_DELAYS = (
    timedelta(minutes=1),
    timedelta(minutes=10),
    timedelta(hours=1),
)
_VARIANT_METADATA_FIELDS = (
    "variant_status",
    "variant_rejected_reason",
    "variant_last_error",
    "variant_failed_at",
    "variants_version",
    "source_etag",
    "source_width",
    "source_height",
    "source_size_bytes",
    "variants",
    "variants_generated_at",
)


class ImageVariantError(RuntimeError):
    """Raised for retryable R2 or image-processing failures."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _clean_etag(value: Any) -> str:
    return str(value or "").strip().strip('"')


def _allowed_slugs() -> set[str]:
    return {
        slug.strip()
        for slug in str(settings.IMAGE_VARIANT_ALLOWED_SLUGS or "").split(",")
        if slug.strip()
    }


def image_variant_enabled_for_slug(slug: str) -> bool:
    if not settings.IMAGE_VARIANT_ON_DEMAND_ENABLED:
        return False
    allowed = _allowed_slugs()
    return not allowed or slug in allowed


def _raw_image_urls(doc: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    for raw in doc.get("images") or []:
        if isinstance(raw, str):
            value = raw.strip()
        elif isinstance(raw, dict):
            value = str(raw.get("url") or raw.get("src") or raw.get("image_url") or "").strip()
        else:
            value = ""
        if value and value not in urls:
            urls.append(value)

    cover = str(doc.get("cover_url") or "").strip()
    if cover and cover not in urls:
        urls.insert(0, cover)
    return urls


def _existing_image_items(doc: dict[str, Any]) -> list[dict[str, Any]]:
    enrichment = doc.get("enrichment") if isinstance(doc.get("enrichment"), dict) else {}
    raw_items = enrichment.get("image_items") if isinstance(enrichment.get("image_items"), list) else []
    return [deepcopy(item) for item in raw_items if isinstance(item, dict)]


def _clear_variant_metadata(item: dict[str, Any]) -> None:
    for field in _VARIANT_METADATA_FIELDS:
        item.pop(field, None)


def normalized_image_items(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Align image metadata with public order while preserving safe existing fields."""
    existing = _existing_image_items(doc)
    by_url = {str(item.get("url") or "").strip(): item for item in existing if item.get("url")}
    by_position = {
        int(item.get("position")): item
        for item in existing
        if isinstance(item.get("position"), int)
    }

    normalized: list[dict[str, Any]] = []
    consumed_ids: set[int] = set()
    for position, url in enumerate(_raw_image_urls(doc), start=1):
        direct = by_url.get(url)
        positional = by_position.get(position)
        source_item = direct or positional
        if source_item is not None:
            consumed_ids.add(id(source_item))
        item = deepcopy(source_item or {})

        old_url = str(item.get("url") or "").strip()
        if old_url and old_url != url:
            _clear_variant_metadata(item)
            item["r2_key"] = r2_key_from_public_url(url)

        item["url"] = url
        item["position"] = position
        if not str(item.get("r2_key") or "").strip():
            item["r2_key"] = r2_key_from_public_url(url)
        normalized.append(item)

    known_keys = {str(item.get("r2_key") or "") for item in normalized}
    known_urls = {str(item.get("url") or "") for item in normalized}
    for item in existing:
        if id(item) in consumed_ids:
            continue
        key = str(item.get("r2_key") or "")
        url = str(item.get("url") or "")
        if (key and key in known_keys) or (url and url in known_urls):
            continue
        normalized.append(item)

    normalized.sort(key=lambda item: int(item.get("position") or 9999))
    return normalized


def _item_variant_terminal(item: dict[str, Any], version: int | None = None) -> bool:
    expected_version = version or settings.IMAGE_VARIANT_VERSION
    if int(item.get("variants_version") or 0) != expected_version:
        return False
    return str(item.get("variant_status") or "") in {"completed", "rejected"}


def destination_needs_image_variants(doc: dict[str, Any]) -> bool:
    items = normalized_image_items(doc)[: settings.IMAGE_VARIANT_MAX_IMAGES_PER_DESTINATION]
    if not items:
        return False
    return any(not _item_variant_terminal(item) for item in items)


def destination_image_variant_status(doc: dict[str, Any]) -> str:
    enrichment = doc.get("enrichment") if isinstance(doc.get("enrichment"), dict) else {}
    if not destination_needs_image_variants(doc):
        return "completed"
    status = str(enrichment.get("image_variant_status") or "pending")
    return status if status in {"pending", "processing", "partial", "failed"} else "pending"


async def ensure_image_variant_indexes() -> None:
    jobs = get_collection(IMAGE_VARIANT_JOB_COLLECTION)
    await jobs.create_index(
        [("slug", 1), ("variant_version", 1)],
        unique=True,
        name="uniq_image_variant_slug_version",
    )
    await jobs.create_index(
        [("status", 1), ("next_retry_at", 1), ("priority", -1), ("created_at", 1)],
        name="image_variant_claim_queue",
    )
    await jobs.create_index(
        [("status", 1), ("started_at", 1)],
        name="image_variant_stale_jobs",
    )


async def enqueue_image_variant_job(doc: dict[str, Any]) -> bool:
    """Create one idempotent job. Returns True when the HTML should avoid caching."""
    slug = str(doc.get("slug") or "").strip()
    if not slug or not image_variant_enabled_for_slug(slug):
        return False
    if not r2_is_configured():
        logger.warning("Image variants enabled for %s but R2 is not configured", slug)
        return False
    if not destination_needs_image_variants(doc):
        return False

    now = _utcnow()
    version = settings.IMAGE_VARIANT_VERSION
    jobs = get_collection(IMAGE_VARIANT_JOB_COLLECTION)
    properties = get_collection("properties")
    key = {"slug": slug, "variant_version": version}

    try:
        await jobs.update_one(
            key,
            {
                "$setOnInsert": {
                    **key,
                    "status": "pending",
                    "priority": 100,
                    "attempt_count": 0,
                    "created_at": now,
                    "next_retry_at": None,
                    "last_error": None,
                }
            },
            upsert=True,
        )
    except DuplicateKeyError:
        pass

    # Reopen a terminal job when images changed or variant metadata was removed.
    await jobs.update_one(
        {**key, "status": {"$in": ["completed", "failed"]}},
        {
            "$set": {
                "status": "pending",
                "attempt_count": 0,
                "next_retry_at": None,
                "last_error": None,
                "completed_at": None,
                "updated_at": now,
            },
            "$unset": {"worker_id": "", "started_at": ""},
        },
    )

    await properties.update_one(
        {"_id": doc["_id"], "enrichment.image_variant_status": {"$ne": "processing"}},
        {
            "$set": {
                "enrichment.image_variant_status": "pending",
                "enrichment.image_variant_version": version,
                "enrichment.image_variant_last_error": None,
                "updated_at": now,
            }
        },
    )
    return True


async def reset_stale_image_variant_jobs() -> int:
    now = _utcnow()
    stale_before = now - timedelta(minutes=settings.IMAGE_VARIANT_STALE_JOB_MINUTES)
    result = await get_collection(IMAGE_VARIANT_JOB_COLLECTION).update_many(
        {"status": "processing", "started_at": {"$lt": stale_before}},
        {
            "$set": {
                "status": "pending",
                "next_retry_at": now,
                "last_error": "Recovered stale processing job",
                "updated_at": now,
            },
            "$unset": {"worker_id": ""},
        },
    )
    return int(result.modified_count)


async def claim_next_image_variant_job(worker_id: str) -> dict[str, Any] | None:
    now = _utcnow()
    return await get_collection(IMAGE_VARIANT_JOB_COLLECTION).find_one_and_update(
        {
            "status": "pending",
            "$or": [
                {"next_retry_at": None},
                {"next_retry_at": {"$exists": False}},
                {"next_retry_at": {"$lte": now}},
            ],
        },
        {
            "$set": {
                "status": "processing",
                "worker_id": worker_id,
                "started_at": now,
                "updated_at": now,
            },
            "$inc": {"attempt_count": 1},
        },
        sort=[("priority", -1), ("created_at", 1)],
        return_document=ReturnDocument.AFTER,
    )


def _required_widths(position: int) -> tuple[int, ...]:
    return HERO_VARIANT_WIDTHS if position == 1 else GALLERY_VARIANT_WIDTHS


def _variant_key(original_key: str, width: int, version: int) -> str:
    path = PurePosixPath(original_key)
    filename = f"{path.stem}-{width}.webp"
    parts = [
        part
        for part in [str(path.parent), "variants", f"v{version}", filename]
        if part and part != "."
    ]
    return "/".join(parts)


def _prepare_rgb_image(source_bytes: bytes) -> tuple[Image.Image, int, int]:
    if not source_bytes:
        raise ImageVariantError("R2 source image is empty")
    if len(source_bytes) > settings.IMAGE_VARIANT_MAX_SOURCE_BYTES:
        raise ImageVariantError(
            f"R2 source image exceeds {settings.IMAGE_VARIANT_MAX_SOURCE_BYTES} bytes"
        )

    try:
        with Image.open(io.BytesIO(source_bytes)) as opened:
            if opened.width * opened.height > settings.IMAGE_VARIANT_MAX_PIXELS:
                raise ValueError("pixel_limit_exceeded")
            opened.load()
            image = ImageOps.exif_transpose(opened)
            width, height = image.size
            if width < settings.IMAGE_VARIANT_MIN_WIDTH:
                raise ValueError("width_too_small")
            if height < settings.IMAGE_VARIANT_MIN_HEIGHT:
                raise ValueError("height_too_small")
            aspect_ratio = width / height
            if not settings.IMAGE_VARIANT_MIN_ASPECT_RATIO <= aspect_ratio <= settings.IMAGE_VARIANT_MAX_ASPECT_RATIO:
                raise ValueError("invalid_aspect_ratio")

            if image.mode in ("RGBA", "LA"):
                background = Image.new("RGB", image.size, (255, 255, 255))
                alpha = image.getchannel("A") if "A" in image.getbands() else None
                background.paste(image.convert("RGBA"), mask=alpha)
                image = background
            elif image.mode == "P":
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")
            return image.copy(), width, height
    except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("invalid_image") from exc


def _generate_variant_bytes(image: Image.Image, width: int) -> tuple[bytes, int, int]:
    target_height = max(1, round(image.height * width / image.width))
    resized = image.resize((width, target_height), Image.Resampling.LANCZOS)
    try:
        output = io.BytesIO()
        resized.save(
            output,
            "WEBP",
            quality=settings.IMAGE_VARIANT_WEBP_QUALITY,
            method=6,
            optimize=True,
        )
        return output.getvalue(), resized.width, resized.height
    finally:
        resized.close()


def _process_image_item_sync(item: dict[str, Any], version: int) -> dict[str, Any]:
    key = str(item.get("r2_key") or r2_key_from_public_url(item.get("url")) or "").strip()
    if not key:
        return {
            "variant_status": "rejected",
            "variant_rejected_reason": "missing_r2_key",
            "variants_version": version,
            "variants": {},
        }

    client = create_r2_client()
    try:
        head = client.head_object(Bucket=settings.R2_BUCKET, Key=key)
        source_size = int(head.get("ContentLength") or 0)
        if source_size > settings.IMAGE_VARIANT_MAX_SOURCE_BYTES:
            return {
                "variant_status": "rejected",
                "variant_rejected_reason": "source_too_large",
                "variants_version": version,
                "source_size_bytes": source_size,
                "variants": {},
            }
        etag = _clean_etag(head.get("ETag"))

        if _item_variant_terminal(item, version) and str(item.get("source_etag") or "") == etag:
            return {"variant_status": "unchanged"}

        response = client.get_object(Bucket=settings.R2_BUCKET, Key=key)
        source_bytes = response["Body"].read()
        image, source_width, source_height = _prepare_rgb_image(source_bytes)
    except ValueError as exc:
        return {
            "variant_status": "rejected",
            "variant_rejected_reason": str(exc),
            "variants_version": version,
            "source_etag": locals().get("etag", ""),
            "variants": {},
        }
    except Exception as exc:
        raise ImageVariantError(f"Failed to read R2 object {key}: {exc}") from exc

    variants: dict[str, dict[str, Any]] = {}
    position = int(item.get("position") or 9999)
    try:
        for target_width in _required_widths(position):
            if source_width < target_width:
                continue
            data, width, height = _generate_variant_bytes(image, target_width)
            variant_key = _variant_key(key, target_width, version)
            client.put_object(
                Bucket=settings.R2_BUCKET,
                Key=variant_key,
                Body=data,
                ContentType="image/webp",
                CacheControl=DEFAULT_CACHE_CONTROL,
            )
            variants[str(target_width)] = {
                "url": public_url_for_key(variant_key),
                "r2_key": variant_key,
                "width": width,
                "height": height,
                "size_bytes": len(data),
                "mime_type": "image/webp",
            }
    except Exception as exc:
        raise ImageVariantError(f"Failed to generate/upload variants for {key}: {exc}") from exc
    finally:
        image.close()

    return {
        "variant_status": "completed",
        "variant_rejected_reason": None,
        "variant_last_error": None,
        "variants_version": version,
        "source_etag": etag,
        "source_width": source_width,
        "source_height": source_height,
        "source_size_bytes": source_size,
        "variants": variants,
        "variants_generated_at": _utcnow(),
    }


async def _persist_normalized_items(doc: dict[str, Any], items: list[dict[str, Any]]) -> None:
    existing = _existing_image_items(doc)
    if existing == items:
        return
    await get_collection("properties").update_one(
        {"_id": doc["_id"]},
        {"$set": {"enrichment.image_items": items, "updated_at": _utcnow()}},
    )


def _array_filter_for_item(item: dict[str, Any]) -> dict[str, Any] | None:
    r2_key = str(item.get("r2_key") or "").strip()
    if r2_key:
        return {"image.r2_key": r2_key}
    url = str(item.get("url") or "").strip()
    if url:
        return {"image.url": url}
    position = item.get("position")
    if isinstance(position, int):
        return {"image.position": position}
    return None


async def _update_image_item(property_id: Any, item: dict[str, Any], updates: dict[str, Any]) -> None:
    array_filter = _array_filter_for_item(item)
    if array_filter is None:
        return
    set_values = {
        f"enrichment.image_items.$[image].{field}": value
        for field, value in updates.items()
        if field != "variant_status" or value != "unchanged"
    }
    if not set_values:
        return
    await get_collection("properties").update_one(
        {"_id": property_id},
        {"$set": {**set_values, "updated_at": _utcnow()}},
        array_filters=[array_filter],
    )


def _retry_delay(attempt_count: int) -> timedelta:
    index = max(0, min(attempt_count - 1, len(RETRY_DELAYS) - 1))
    return RETRY_DELAYS[index]


async def process_image_variant_job(job: dict[str, Any]) -> dict[str, Any]:
    slug = str(job.get("slug") or "").strip()
    version = int(job.get("variant_version") or settings.IMAGE_VARIANT_VERSION)
    attempt_count = int(job.get("attempt_count") or 1)
    jobs = get_collection(IMAGE_VARIANT_JOB_COLLECTION)
    properties = get_collection("properties")
    now = _utcnow()

    doc = await properties.find_one({"slug": slug})
    if not doc:
        await jobs.update_one(
            {"_id": job["_id"]},
            {
                "$set": {
                    "status": "failed",
                    "last_error": "Property not found",
                    "completed_at": now,
                    "updated_at": now,
                },
                "$unset": {"worker_id": ""},
            },
        )
        return {"status": "failed", "slug": slug, "error": "Property not found"}

    items = normalized_image_items(doc)
    await _persist_normalized_items(doc, items)
    process_items = items[: settings.IMAGE_VARIANT_MAX_IMAGES_PER_DESTINATION]
    await properties.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "enrichment.image_variant_status": "processing",
                "enrichment.image_variant_version": version,
                "enrichment.image_variant_started_at": now,
                "enrichment.image_variant_total": len(process_items),
                "enrichment.image_variant_processed": 0,
                "enrichment.image_variant_last_error": None,
                "updated_at": now,
            }
        },
    )

    completed = 0
    rejected = 0
    failed = 0
    errors: list[str] = []

    for item in process_items:
        label = str(item.get("r2_key") or item.get("url") or item.get("position") or "image")
        try:
            result = await asyncio.to_thread(_process_image_item_sync, item, version)
            status = result.get("variant_status")
            if status == "unchanged":
                completed += 1
            elif status == "rejected":
                rejected += 1
                await _update_image_item(doc["_id"], item, result)
            else:
                completed += 1
                await _update_image_item(doc["_id"], item, result)
        except Exception as exc:
            failed += 1
            message = f"{label}: {exc}"
            errors.append(message)
            await _update_image_item(
                doc["_id"],
                item,
                {
                    "variant_status": "failed",
                    "variant_last_error": str(exc)[:1000],
                    "variant_failed_at": _utcnow(),
                    "variants_version": version,
                },
            )

        await properties.update_one(
            {"_id": doc["_id"]},
            {
                "$set": {
                    "enrichment.image_variant_processed": completed + rejected + failed,
                    "updated_at": _utcnow(),
                }
            },
        )

    finished_at = _utcnow()
    if failed == 0:
        destination_status = "completed"
        job_status = "completed"
        next_retry_at = None
    elif attempt_count < MAX_JOB_ATTEMPTS:
        destination_status = "partial" if completed or rejected else "failed"
        job_status = "pending"
        next_retry_at = finished_at + _retry_delay(attempt_count)
    else:
        destination_status = "partial" if completed or rejected else "failed"
        job_status = "failed"
        next_retry_at = None

    error_text = "; ".join(errors)[:2000] if errors else None
    await properties.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "enrichment.image_variant_status": destination_status,
                "enrichment.image_variant_completed_at": finished_at if job_status == "completed" else None,
                "enrichment.image_variant_processed": completed + rejected + failed,
                "enrichment.image_variant_completed_count": completed,
                "enrichment.image_variant_rejected_count": rejected,
                "enrichment.image_variant_failed_count": failed,
                "enrichment.image_variant_last_error": error_text,
                "updated_at": finished_at,
            }
        },
    )
    await jobs.update_one(
        {"_id": job["_id"]},
        {
            "$set": {
                "status": job_status,
                "next_retry_at": next_retry_at,
                "last_error": error_text,
                "completed_at": finished_at if job_status == "completed" else None,
                "updated_at": finished_at,
            },
            "$unset": {"worker_id": ""},
        },
    )
    return {
        "status": destination_status,
        "slug": slug,
        "completed": completed,
        "rejected": rejected,
        "failed": failed,
        "next_retry_at": next_retry_at,
    }


async def process_next_image_variant_job(worker_id: str | None = None) -> dict[str, Any] | None:
    hostname = os.uname().nodename if hasattr(os, "uname") else "worker"
    worker = worker_id or f"{hostname}-{uuid.uuid4().hex[:8]}"
    job = await claim_next_image_variant_job(worker)
    if not job:
        return None
    return await process_image_variant_job(job)


def _variant_values(item: dict[str, Any]) -> list[dict[str, Any]]:
    if int(item.get("variants_version") or 0) != settings.IMAGE_VARIANT_VERSION:
        return []
    if str(item.get("variant_status") or "") != "completed":
        return []
    variants = item.get("variants") if isinstance(item.get("variants"), dict) else {}
    values: list[dict[str, Any]] = []
    for key, value in variants.items():
        if not isinstance(value, dict) or not value.get("url"):
            continue
        try:
            width = int(value.get("width") or key)
        except (TypeError, ValueError):
            continue
        values.append({**value, "width": width})
    return sorted(values, key=lambda value: value["width"])


def _choose_variant(
    variants: Iterable[dict[str, Any]],
    preferred_widths: tuple[int, ...],
) -> dict[str, Any] | None:
    by_width = {int(value["width"]): value for value in variants}
    for width in preferred_widths:
        if width in by_width:
            return by_width[width]
    values = sorted(by_width.values(), key=lambda value: int(value["width"]))
    return values[-1] if values else None


def gallery_image_payloads(doc: dict[str, Any], limit: int = 5) -> list[dict[str, Any]]:
    """Build responsive metadata while retaining the original URL as fallback."""
    items = normalized_image_items(doc)
    by_url = {str(item.get("url") or "").strip(): item for item in items}
    by_position = {int(item.get("position") or 0): item for item in items}
    payloads: list[dict[str, Any]] = []

    for index, original_url in enumerate(_raw_image_urls(doc)[:limit], start=1):
        item = by_url.get(original_url) or by_position.get(index) or {}
        variants = _variant_values(item)
        selected = _choose_variant(variants, (768, 480, 1280, 320))
        thumb = _choose_variant(variants, (320, 480, 768, 1280))
        srcset = ", ".join(
            f"{value['url']} {int(value['width'])}w"
            for value in variants
        )
        width = int((selected or {}).get("width") or item.get("width") or 1600)
        height = int((selected or {}).get("height") or item.get("height") or 1200)
        thumb_width = int((thumb or {}).get("width") or item.get("width") or width)
        thumb_height = int((thumb or {}).get("height") or item.get("height") or height)
        payloads.append(
            {
                "original_url": original_url,
                "src": str((selected or {}).get("url") or original_url),
                "srcset": srcset,
                "sizes": "(max-width: 767px) 100vw, 75vw",
                "width": width,
                "height": height,
                "thumb_src": str((thumb or {}).get("url") or original_url),
                "thumb_srcset": srcset,
                "thumb_sizes": "86px",
                "thumb_width": thumb_width,
                "thumb_height": thumb_height,
                "has_variants": bool(variants),
            }
        )
    return payloads
