#!/usr/bin/env python3
"""
Bro Dewata long-running Google Maps image worker.

The worker claims one property at a time from MongoDB, collects its Google Maps
photos through Playwright, converts them to WebP, uploads them to Cloudflare R2,
and writes the resulting CDN URLs back to the property.

Manual requests created from the admin UI use `enrichment.image_requested=true`
and bypass the automatic minimum rating/review filter. They still respect
Mandatory Lock and only run for properties without images.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import socket
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

import aiohttp
from playwright.async_api import Browser, BrowserContext, Page, async_playwright
from pymongo import ReturnDocument
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

import image_worker_r2_mongo as base

logger = logging.getLogger("bro_dewata_image_worker_daemon")

RUN_MODE = os.environ.get("RUN_MODE", "daemon").strip().lower()
IDLE_SLEEP_SECONDS = base.env_float("IDLE_SLEEP_SECONDS", 60.0)
MAX_IMAGE_RETRIES = base.env_int("MAX_IMAGE_RETRIES", 3)
PROCESSING_TIMEOUT_MINUTES = base.env_int("PROCESSING_TIMEOUT_MINUTES", 360)
FAILED_RETRY_DELAY_MINUTES = base.env_int("FAILED_RETRY_DELAY_MINUTES", 60)
PLACE_DELAY_MIN_SECONDS = base.env_float("PLACE_DELAY_MIN_SECONDS", 10.0)
PLACE_DELAY_MAX_SECONDS = base.env_float("PLACE_DELAY_MAX_SECONDS", 25.0)
WORKER_ID = f"{socket.gethostname()}-pid-{os.getpid()}"

if RUN_MODE not in {"daemon", "until_empty"}:
    raise RuntimeError("RUN_MODE must be either 'daemon' or 'until_empty'")
if MAX_IMAGE_RETRIES < 1:
    raise RuntimeError("MAX_IMAGE_RETRIES must be >= 1")
if PLACE_DELAY_MAX_SECONDS < PLACE_DELAY_MIN_SECONDS:
    raise RuntimeError("PLACE_DELAY_MAX_SECONDS must be >= PLACE_DELAY_MIN_SECONDS")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def get_retry_count(doc: Dict[str, Any]) -> int:
    value = base.get_doc_value(doc, "enrichment.image_retry_count", 0)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


async def delay_between_places() -> None:
    delay = random.uniform(PLACE_DELAY_MIN_SECONDS, PLACE_DELAY_MAX_SECONDS)
    logger.info("⏳ Waiting %.1f seconds before next place...", delay)
    await asyncio.sleep(delay)


def build_claim_query() -> Dict[str, Any]:
    failed_retry_before = now_utc() - timedelta(minutes=FAILED_RETRY_DELAY_MINUTES)

    status_query = {
        "$or": [
            {"enrichment.image_status": "pending"},
            {"enrichment.image_status": {"$exists": False}},
            {
                "$and": [
                    {"enrichment.image_status": "failed"},
                    {
                        "$or": [
                            {"enrichment.image_failed_at": {"$lte": failed_retry_before}},
                            {"enrichment.image_failed_at": {"$exists": False}},
                        ]
                    },
                ]
            },
        ]
    }
    quality_or_manual_request = {
        "$or": [
            {
                "$and": [
                    {"source.rating": {"$gte": base.MIN_RATING}},
                    {"source.user_ratings_total": {"$gte": base.MIN_REVIEWS}},
                ]
            },
            {"enrichment.image_requested": True},
        ]
    }

    return {
        "$and": [
            {"mandatory_lock": {"$ne": True}},
            quality_or_manual_request,
            {
                "$or": [
                    {"images": {"$exists": False}},
                    {"images": {"$eq": []}},
                    {"enrichment.image_count": 0},
                ]
            },
            {
                "$or": [
                    {"cover_url": {"$exists": False}},
                    {"cover_url": None},
                    {"cover_url": ""},
                ]
            },
            status_query,
            {
                "$or": [
                    {"enrichment.image_retry_count": {"$exists": False}},
                    {"enrichment.image_retry_count": {"$lt": MAX_IMAGE_RETRIES}},
                ]
            },
            {"slug": {"$exists": True, "$ne": ""}},
            {"nama_tempat": {"$exists": True, "$ne": ""}},
            {"alamat.alamat_lengkap": {"$exists": True, "$ne": ""}},
        ]
    }


def claim_next_property(collection: Collection) -> Optional[Dict[str, Any]]:
    query = build_claim_query()
    sort = [
        ("enrichment.image_requested", -1),
        ("enrichment.image_requested_at", 1),
        ("source.user_ratings_total", -1),
        ("source.rating", -1),
        ("created_at", 1),
    ]

    if base.DRY_RUN:
        doc = collection.find_one(query, sort=sort)
        if doc:
            logger.info("🧪 DRY_RUN: would claim document id=%s", doc.get("_id"))
        return doc

    now = now_utc()
    try:
        return collection.find_one_and_update(
            query,
            {
                "$set": {
                    "enrichment.image_status": "processing",
                    "enrichment.image_started_at": now,
                    "enrichment.image_worker_id": WORKER_ID,
                    "updated_at": now,
                },
                "$unset": {"enrichment.image_error": ""},
            },
            sort=sort,
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        logger.error("❌ Failed to claim next property: %s", exc)
        return None


def reset_stale_processing(collection: Collection) -> int:
    cutoff = now_utc() - timedelta(minutes=PROCESSING_TIMEOUT_MINUTES)
    if base.DRY_RUN:
        return collection.count_documents(
            {
                "enrichment.image_status": "processing",
                "enrichment.image_started_at": {"$lte": cutoff},
            }
        )

    result = collection.update_many(
        {
            "enrichment.image_status": "processing",
            "enrichment.image_started_at": {"$lte": cutoff},
        },
        {
            "$set": {
                "enrichment.image_status": "pending",
                "enrichment.image_error": "Reset stale processing image job",
                "updated_at": now_utc(),
            },
            "$unset": {"enrichment.image_worker_id": ""},
        },
    )
    if result.modified_count:
        logger.warning("♻️ Reset %d stale processing document(s).", result.modified_count)
    return int(result.modified_count)


def mark_image_failed_with_retry(
    collection: Collection,
    doc: Dict[str, Any],
    error_message: str,
) -> str:
    doc_id = doc["_id"]
    next_retry_count = get_retry_count(doc) + 1
    final_status = "failed_permanent" if next_retry_count >= MAX_IMAGE_RETRIES else "failed"

    if base.DRY_RUN:
        logger.info(
            "🧪 DRY_RUN: would mark %s retry=%d status=%s error=%s",
            doc_id,
            next_retry_count,
            final_status,
            error_message,
        )
        return final_status

    now = now_utc()
    collection.update_one(
        {"_id": doc_id},
        {
            "$set": {
                "images": [],
                "cover_url": "",
                "enrichment.image_status": final_status,
                "enrichment.image_requested": final_status != "failed_permanent",
                "enrichment.image_count": 0,
                "enrichment.image_failed_at": now,
                "enrichment.image_generated_at": now,
                "enrichment.image_provider": "cloudflare_r2",
                "enrichment.image_source_mode": "google_maps_playwright",
                "enrichment.image_error": str(error_message)[:500],
                "enrichment.image_retry_count": next_retry_count,
                "enrichment.image_worker_id": WORKER_ID,
                "updated_at": now,
            }
        },
    )
    return final_status


def mark_image_success_direct(
    collection: Collection,
    doc: Dict[str, Any],
    uploaded_urls: list[str],
    r2_items: list[Dict[str, Any]],
) -> None:
    if base.DRY_RUN:
        logger.info("🧪 DRY_RUN: would mark completed with %d images.", len(uploaded_urls))
        return

    now = now_utc()
    collection.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "images": uploaded_urls,
                "cover_url": uploaded_urls[0] if uploaded_urls else "",
                "image_attributions": [],
                "enrichment.image_status": "completed",
                "enrichment.image_requested": False,
                "enrichment.image_count": len(uploaded_urls),
                "enrichment.image_generated_at": now,
                "enrichment.image_provider": "cloudflare_r2",
                "enrichment.image_source_mode": "google_maps_playwright",
                "enrichment.image_r2_prefix": base.R2_PATH_PREFIX,
                "enrichment.image_items": r2_items,
                "enrichment.image_worker_id": WORKER_ID,
                "updated_at": now,
            },
            "$unset": {"enrichment.image_error": ""},
        },
    )


async def process_claimed_property(
    collection: Collection,
    page: Page,
    session: aiohttp.ClientSession,
    r2_client: Any,
    doc: Dict[str, Any],
) -> Tuple[str, int]:
    doc_id = doc["_id"]
    slug = str(doc.get("slug") or "").strip()
    name = str(doc.get("nama_tempat") or doc.get("name") or "").strip()
    address = str(base.get_doc_value(doc, "alamat.alamat_lengkap", "") or "").strip()
    google_maps_url = base.get_doc_value(doc, "source.google_maps_url", None)
    manually_requested = base.get_doc_value(doc, "enrichment.image_requested", False) is True

    logger.info(
        "📍 Processing %s | slug=%s | manual=%s | retry=%d | worker=%s",
        name,
        slug,
        manually_requested,
        get_retry_count(doc),
        WORKER_ID,
    )

    if not slug or not name or not address:
        return mark_image_failed_with_retry(collection, doc, "Missing slug/name/address"), 0

    try:
        photo_urls = await base.scrape_place_photos(
            page=page,
            name=name,
            address=address,
            google_maps_url=str(google_maps_url) if google_maps_url else None,
        )
        if not photo_urls:
            return mark_image_failed_with_retry(collection, doc, "No photo URLs found"), 0

        if base.DRY_RUN:
            logger.info("🧪 DRY_RUN: skip download/upload/update for %s", slug)
            return "dry_run", 0

        r2_items = await base.download_convert_upload_images(
            session=session,
            r2_client=r2_client,
            slug=slug,
            photo_urls=photo_urls,
        )
        uploaded_urls = [item["url"] for item in r2_items]
        if not uploaded_urls:
            return mark_image_failed_with_retry(
                collection,
                doc,
                "Photos found but no image passed download/convert/upload limits",
            ), 0

        mark_image_success_direct(collection, doc, uploaded_urls, r2_items)
        logger.info("✅ Completed %s: %d images uploaded.", slug, len(uploaded_urls))
        return "completed", len(uploaded_urls)
    except Exception as exc:
        logger.exception("💥 Failed processing %s: %s", slug or doc_id, exc)
        return mark_image_failed_with_retry(collection, doc, str(exc)), 0


async def main() -> None:
    base.validate_config()
    logger.info(
        "🚀 Image worker starting mode=%s worker=%s manual requests enabled",
        RUN_MODE,
        WORKER_ID,
    )

    collection = base.get_collection()
    r2_client = base.create_r2_client()
    reset_stale_processing(collection)

    processed = completed = failed = uploaded_images = 0
    processed_since_restart = 0
    started_at = time.monotonic()
    browser: Optional[Browser] = None
    context: Optional[BrowserContext] = None
    page: Optional[Page] = None

    async with async_playwright() as playwright:
        browser, context, page = await base.launch_browser_context(playwright)
        async with aiohttp.ClientSession(
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
            }
        ) as session:
            while True:
                doc = claim_next_property(collection)
                if not doc:
                    if RUN_MODE == "until_empty":
                        break
                    await asyncio.sleep(IDLE_SLEEP_SECONDS)
                    reset_stale_processing(collection)
                    continue

                assert page is not None
                processed += 1
                processed_since_restart += 1
                status, uploaded_count = await process_claimed_property(
                    collection=collection,
                    page=page,
                    session=session,
                    r2_client=r2_client,
                    doc=doc,
                )
                uploaded_images += uploaded_count
                if status == "completed":
                    completed += 1
                elif status in {"failed", "failed_permanent"}:
                    failed += 1

                logger.info(
                    "📈 Progress processed=%d completed=%d failed=%d uploaded=%d elapsed=%.1fs",
                    processed,
                    completed,
                    failed,
                    uploaded_images,
                    time.monotonic() - started_at,
                )

                if processed_since_restart >= base.RESTART_BROWSER_EVERY:
                    await base.close_browser_context(browser, context)
                    await base.human_delay(3.0, 6.0)
                    browser, context, page = await base.launch_browser_context(playwright)
                    processed_since_restart = 0
                    logger.info("✅ Fresh Playwright browser session started.")

                await delay_between_places()

        await base.close_browser_context(browser, context)

    logger.info(
        "🏁 Worker stopped processed=%d completed=%d failed=%d uploaded=%d",
        processed,
        completed,
        failed,
        uploaded_images,
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("🚫 Interrupted by user.")
    except Exception as exc:
        logger.critical("💥 Fatal error: %s", exc)
        raise
