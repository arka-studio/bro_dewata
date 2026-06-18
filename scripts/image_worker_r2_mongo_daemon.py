#!/usr/bin/env python3
"""
Bro Dewata long-run image worker daemon.

This daemon reuses the existing image_worker_r2_mongo.py scraping/download/R2 helpers,
but changes the orchestration model from a finite batch to an atomic one-document-at-a-time
long-running worker.

Key behavior:
- Uses only the existing MongoDB `properties` collection; no extra log collection.
- Claims one eligible property atomically with find_one_and_update().
- Processes every eligible document over time, not just the first batch.
- Updates the property document directly after each success/failure.
- Supports daemon mode with idle sleep, or until_empty mode that exits when no work remains.
- Adds retry limits, stale processing reset, browser restart, and delay between places.

Run daemon:
    RUN_MODE=daemon DRY_RUN=false python scripts/image_worker_r2_mongo_daemon.py

Run once until current queue is empty:
    RUN_MODE=until_empty DRY_RUN=false python scripts/image_worker_r2_mongo_daemon.py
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


# -----------------------------------------------------------------------------
# Daemon configuration
# -----------------------------------------------------------------------------

RUN_MODE = os.environ.get("RUN_MODE", "daemon").strip().lower()
IDLE_SLEEP_SECONDS = base.env_float("IDLE_SLEEP_SECONDS", 60.0)

MAX_IMAGE_RETRIES = base.env_int("MAX_IMAGE_RETRIES", 3)
PROCESSING_TIMEOUT_MINUTES = base.env_int("PROCESSING_TIMEOUT_MINUTES", 360)
FAILED_RETRY_DELAY_MINUTES = base.env_int("FAILED_RETRY_DELAY_MINUTES", 60)
PROGRESS_DB_STATS_EVERY = base.env_int("PROGRESS_DB_STATS_EVERY", 5)

PLACE_DELAY_MIN_SECONDS = base.env_float("PLACE_DELAY_MIN_SECONDS", 10.0)
PLACE_DELAY_MAX_SECONDS = base.env_float("PLACE_DELAY_MAX_SECONDS", 25.0)

WORKER_ID = f"{socket.gethostname()}-pid-{os.getpid()}"

if RUN_MODE not in {"daemon", "until_empty"}:
    raise RuntimeError("RUN_MODE must be either 'daemon' or 'until_empty'")

if MAX_IMAGE_RETRIES < 1:
    raise RuntimeError("MAX_IMAGE_RETRIES must be >= 1")

if PLACE_DELAY_MAX_SECONDS < PLACE_DELAY_MIN_SECONDS:
    raise RuntimeError("PLACE_DELAY_MAX_SECONDS must be >= PLACE_DELAY_MIN_SECONDS")


# -----------------------------------------------------------------------------
# Utility helpers
# -----------------------------------------------------------------------------


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def format_duration(seconds: float) -> str:
    seconds_int = max(0, int(seconds))
    hours, rem = divmod(seconds_int, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


async def delay_between_places() -> None:
    delay = random.uniform(PLACE_DELAY_MIN_SECONDS, PLACE_DELAY_MAX_SECONDS)
    logger.info("⏳ Waiting %.1f seconds before next place...", delay)
    await asyncio.sleep(delay)


def get_retry_count(doc: Dict[str, Any]) -> int:
    value = base.get_doc_value(doc, "enrichment.image_retry_count", 0)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


# -----------------------------------------------------------------------------
# MongoDB query / lifecycle
# -----------------------------------------------------------------------------


def build_claim_query() -> Dict[str, Any]:
    """Return eligible image job query using source.rating/source.user_ratings_total."""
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

    return {
        "$and": [
            {"mandatory_lock": {"$ne": True}},
            {"source.rating": {"$gte": base.MIN_RATING}},
            {"source.user_ratings_total": {"$gte": base.MIN_REVIEWS}},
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


def build_pending_count_query() -> Dict[str, Any]:
    return build_claim_query()


def claim_next_property(collection: Collection) -> Optional[Dict[str, Any]]:
    """Atomically claim one eligible property document."""
    query = build_claim_query()
    sort = [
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
                "$unset": {
                    "enrichment.image_error": "",
                },
            },
            sort=sort,
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        logger.error("❌ Failed to claim next property: %s", exc)
        return None


def reset_stale_processing(collection: Collection) -> int:
    """Reset old processing jobs so a crashed worker does not block them forever."""
    cutoff = now_utc() - timedelta(minutes=PROCESSING_TIMEOUT_MINUTES)

    if base.DRY_RUN:
        count = collection.count_documents(
            {
                "enrichment.image_status": "processing",
                "enrichment.image_started_at": {"$lte": cutoff},
            }
        )
        if count:
            logger.info("🧪 DRY_RUN: would reset %d stale processing document(s).", count)
        return count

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
            "$unset": {
                "enrichment.image_worker_id": "",
            },
        },
    )
    if result.modified_count:
        logger.warning("♻️ Reset %d stale processing document(s).", result.modified_count)
    return int(result.modified_count)


def mark_image_failed_with_retry(collection: Collection, doc: Dict[str, Any], error_message: str) -> str:
    """Mark failure directly on `properties`; moves to failed_permanent after retry limit."""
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
    """Mark completed directly on `properties` and keep images as array of URL strings."""
    doc_id = doc["_id"]

    if base.DRY_RUN:
        logger.info("🧪 DRY_RUN: would mark completed with %d images.", len(uploaded_urls))
        return

    now = now_utc()
    collection.update_one(
        {"_id": doc_id},
        {
            "$set": {
                "images": uploaded_urls,
                "cover_url": uploaded_urls[0] if uploaded_urls else "",
                "image_attributions": [],
                "enrichment.image_status": "completed",
                "enrichment.image_count": len(uploaded_urls),
                "enrichment.image_generated_at": now,
                "enrichment.image_provider": "cloudflare_r2",
                "enrichment.image_source_mode": "google_maps_playwright",
                "enrichment.image_r2_prefix": base.R2_PATH_PREFIX,
                "enrichment.image_items": r2_items,
                "enrichment.image_worker_id": WORKER_ID,
                "updated_at": now,
            },
            "$unset": {
                "enrichment.image_error": "",
            },
        },
    )


def get_db_stats(collection: Collection) -> Dict[str, int]:
    """Compute progress stats from properties only; no log collection is used."""
    return {
        "remaining_pending": collection.count_documents(build_pending_count_query()),
        "processing": collection.count_documents({"enrichment.image_status": "processing"}),
        "completed": collection.count_documents({"enrichment.image_status": "completed"}),
        "failed": collection.count_documents({"enrichment.image_status": "failed"}),
        "failed_permanent": collection.count_documents({"enrichment.image_status": "failed_permanent"}),
    }


def log_progress_summary(
    collection: Collection,
    processed: int,
    completed: int,
    failed: int,
    failed_permanent: int,
    skipped: int,
    dry_run_count: int,
    uploaded_images: int,
    started_at: float,
    include_db_stats: bool,
) -> None:
    elapsed = time.monotonic() - started_at
    avg = elapsed / processed if processed else 0

    if include_db_stats:
        stats = get_db_stats(collection)
        logger.info(
            "📈 Run progress: processed=%d | completed=%d | failed=%d | failed_permanent=%d | skipped=%d | dry_run=%d | uploaded_images=%d | elapsed=%s | avg=%s/doc | remaining_pending=%d | db_processing=%d | db_completed=%d | db_failed=%d | db_failed_permanent=%d",
            processed,
            completed,
            failed,
            failed_permanent,
            skipped,
            dry_run_count,
            uploaded_images,
            format_duration(elapsed),
            format_duration(avg),
            stats["remaining_pending"],
            stats["processing"],
            stats["completed"],
            stats["failed"],
            stats["failed_permanent"],
        )
    else:
        logger.info(
            "📈 Run progress: processed=%d | completed=%d | failed=%d | failed_permanent=%d | skipped=%d | dry_run=%d | uploaded_images=%d | elapsed=%s | avg=%s/doc",
            processed,
            completed,
            failed,
            failed_permanent,
            skipped,
            dry_run_count,
            uploaded_images,
            format_duration(elapsed),
            format_duration(avg),
        )


# -----------------------------------------------------------------------------
# Processing
# -----------------------------------------------------------------------------


async def process_claimed_property(
    collection: Collection,
    page: Page,
    session: aiohttp.ClientSession,
    r2_client: Any,
    doc: Dict[str, Any],
) -> Tuple[str, int]:
    """Process one already-claimed document. Returns (status, uploaded_count)."""
    doc_id = doc["_id"]
    slug = str(doc.get("slug") or "").strip()
    name = str(doc.get("nama_tempat") or doc.get("name") or "").strip()
    address = str(base.get_doc_value(doc, "alamat.alamat_lengkap", "") or "").strip()
    google_maps_url = base.get_doc_value(doc, "source.google_maps_url", None)
    rating = base.get_doc_value(doc, "source.rating", None)
    reviews = base.get_doc_value(doc, "source.user_ratings_total", None)

    logger.info("--------------------------------------------------------------------------------")
    logger.info(
        "📍 Claimed document: %s | slug=%s | rating=%s | reviews=%s | retry=%d | worker=%s",
        name,
        slug,
        rating,
        reviews,
        get_retry_count(doc),
        WORKER_ID,
    )

    if not slug or not name or not address:
        status = mark_image_failed_with_retry(collection, doc, "Missing slug/name/address")
        return status, 0

    try:
        photo_urls = await base.scrape_place_photos(
            page=page,
            name=name,
            address=address,
            google_maps_url=str(google_maps_url) if google_maps_url else None,
        )

        if not photo_urls:
            status = mark_image_failed_with_retry(collection, doc, "No photo URLs found")
            return status, 0

        logger.info(
            "📥 Found %d photo URLs. Processing top %d with concurrency=%d...",
            len(photo_urls),
            min(len(photo_urls), base.MAX_IMAGES_PER_PLACE),
            base.IMAGE_DOWNLOAD_CONCURRENCY,
        )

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
            status = mark_image_failed_with_retry(
                collection,
                doc,
                "Photos found but no image passed download/convert/upload limits",
            )
            return status, 0

        mark_image_success_direct(collection, doc, uploaded_urls, r2_items)
        logger.info("✅ Completed %s: %d images uploaded.", slug, len(uploaded_urls))
        return "completed", len(uploaded_urls)

    except Exception as exc:
        logger.exception("💥 Failed processing %s: %s", slug or doc_id, exc)
        status = mark_image_failed_with_retry(collection, doc, str(exc))
        return status, 0


async def main() -> None:
    base.validate_config()

    logger.info("================================================================================")
    logger.info("🚀 Bro Dewata long-run image worker daemon starting...")
    logger.info(
        "⚙️ Config: mode=%s | dry_run=%s | worker=%s | restart_every=%d | place_delay=%.1f-%.1fs | max_retries=%d | stale_timeout=%dm | failed_retry_delay=%dm | max_images=%d | download_concurrency=%d | source<=%.2fMB | webp<=%.2fMB | max_dim=%d",
        RUN_MODE,
        base.DRY_RUN,
        WORKER_ID,
        base.RESTART_BROWSER_EVERY,
        PLACE_DELAY_MIN_SECONDS,
        PLACE_DELAY_MAX_SECONDS,
        MAX_IMAGE_RETRIES,
        PROCESSING_TIMEOUT_MINUTES,
        FAILED_RETRY_DELAY_MINUTES,
        base.MAX_IMAGES_PER_PLACE,
        base.IMAGE_DOWNLOAD_CONCURRENCY,
        base.MAX_SOURCE_IMAGE_MB,
        base.MAX_WEBP_IMAGE_MB,
        base.MAX_IMAGE_DIMENSION,
    )

    collection = base.get_collection()
    r2_client = base.create_r2_client()

    processed_count = 0
    completed_count = 0
    failed_count = 0
    failed_permanent_count = 0
    skipped_count = 0
    dry_run_count = 0
    uploaded_image_count = 0
    processed_since_browser_restart = 0
    started_at = time.monotonic()

    reset_stale_processing(collection)

    browser: Optional[Browser] = None
    context: Optional[BrowserContext] = None
    page: Optional[Page] = None

    async with async_playwright() as playwright:
        browser, context, page = await base.launch_browser_context(playwright)
        logger.info("🕸️ Playwright browser launched.")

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
                    log_progress_summary(
                        collection=collection,
                        processed=processed_count,
                        completed=completed_count,
                        failed=failed_count,
                        failed_permanent=failed_permanent_count,
                        skipped=skipped_count,
                        dry_run_count=dry_run_count,
                        uploaded_images=uploaded_image_count,
                        started_at=started_at,
                        include_db_stats=True,
                    )

                    if RUN_MODE == "until_empty":
                        logger.info("🎉 No eligible image documents found. RUN_MODE=until_empty, exiting.")
                        break

                    logger.info("💤 No eligible image document found. Sleeping %.1f seconds...", IDLE_SLEEP_SECONDS)
                    await asyncio.sleep(IDLE_SLEEP_SECONDS)
                    reset_stale_processing(collection)
                    continue

                assert page is not None
                processed_count += 1
                processed_since_browser_restart += 1

                status, uploaded_count = await process_claimed_property(
                    collection=collection,
                    page=page,
                    session=session,
                    r2_client=r2_client,
                    doc=doc,
                )

                if status == "completed":
                    completed_count += 1
                    uploaded_image_count += uploaded_count
                elif status == "failed":
                    failed_count += 1
                elif status == "failed_permanent":
                    failed_permanent_count += 1
                elif status == "dry_run":
                    dry_run_count += 1
                else:
                    skipped_count += 1

                include_db_stats = processed_count == 1 or processed_count % PROGRESS_DB_STATS_EVERY == 0
                log_progress_summary(
                    collection=collection,
                    processed=processed_count,
                    completed=completed_count,
                    failed=failed_count,
                    failed_permanent=failed_permanent_count,
                    skipped=skipped_count,
                    dry_run_count=dry_run_count,
                    uploaded_images=uploaded_image_count,
                    started_at=started_at,
                    include_db_stats=include_db_stats,
                )

                if processed_since_browser_restart >= base.RESTART_BROWSER_EVERY:
                    logger.info("♻️ Restarting browser after %d processed place(s)...", processed_since_browser_restart)
                    await base.close_browser_context(browser, context)
                    await base.human_delay(3.0, 6.0)
                    browser, context, page = await base.launch_browser_context(playwright)
                    processed_since_browser_restart = 0
                    logger.info("✅ Fresh Playwright browser session started.")

                await delay_between_places()

        await base.close_browser_context(browser, context)

    logger.info("================================================================================")
    logger.info(
        "🏁 Final summary: processed=%d | completed=%d | failed=%d | failed_permanent=%d | skipped=%d | dry_run=%d | uploaded_images=%d | total_elapsed=%s",
        processed_count,
        completed_count,
        failed_count,
        failed_permanent_count,
        skipped_count,
        dry_run_count,
        uploaded_image_count,
        format_duration(time.monotonic() - started_at),
    )
    logger.info("🎉 Image worker stopped.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("🚫 Interrupted by user. Exiting gracefully.")
    except Exception as exc:
        logger.critical("💥 Fatal error: %s", exc)
        raise
