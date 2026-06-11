#!/usr/bin/env python3
"""
Long-run wrapper for filling empty property images from Google Maps.

Why this wrapper exists:
- `--limit 0` means process every pending property.
- It fetches one pending document at a time, so MongoDB cursors do not stay idle
  during long Google Maps scraping delays.
- It supports random delay, cooldown, max consecutive failure guard, and periodic
  Chromium restarts to avoid long-run browser memory crashes.
- It only processes properties that meet the minimum rating/review threshold,
  starting from the highest-rated and most-reviewed properties first.

Examples:
    python scripts/fill_property_images_long_run.py --limit 0 --max-photos 5 --delay-min 45 --delay-max 120 --apply --yes
    python scripts/fill_property_images_long_run.py --limit 10 --max-photos 5 --apply
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import sys
from typing import Any

from playwright.async_api import async_playwright
from pymongo import MongoClient
from pymongo.collection import Collection

from scripts.fill_property_images_from_google_maps import (
    bypass_antibot_signatures,
    build_query,
    env_first,
    has_images,
    load_env_file,
    property_name,
    require_s3_for_apply,
    s3_config,
    scrape_photos_for_property,
    update_failure,
    update_success,
)
from scripts.property_quality_filter import add_property_quality_filter
from scripts.safe_google_image_upload import upload_photos_to_s3

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("property_image_long_run")


def parse_args() -> argparse.Namespace:
    load_env_file()
    parser = argparse.ArgumentParser(
        description="Long-running Google Maps image filler with safe delays and cooldowns.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--mongo-uri", default=env_first("MONGO_URI"))
    parser.add_argument("--db", default=env_first("MONGO_DB_NAME", default="bro_dewata"))
    parser.add_argument("--collection", default="properties")
    parser.add_argument("--slug", default="", help="Process one property by slug.")
    parser.add_argument("--limit", type=int, default=10, help="Maximum properties. Use 0 for all pending.")
    parser.add_argument("--max-photos", type=int, default=5)
    parser.add_argument("--force", action="store_true", help="Reprocess even when images already exist.")
    parser.add_argument("--include-failed", action="store_true", help="Retry failed/no_images_found items.")
    parser.add_argument("--status", default="", help="Optional status filter, e.g. published or draft.")
    parser.add_argument("--mode", choices=["owner-first", "owner-only", "all-only"], default="owner-first")
    parser.add_argument("--headful", action="store_true", help="Run browser non-headless for debugging.")
    parser.add_argument("--apply", action="store_true", help="Write updates to MongoDB. Without this, dry-run only.")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation prompt.")
    parser.add_argument("--delay-min", type=float, default=45.0, help="Minimum delay after each property.")
    parser.add_argument("--delay-max", type=float, default=120.0, help="Maximum delay after each property.")
    parser.add_argument("--cooldown-every", type=int, default=50, help="Pause after every N processed properties. Use 0 to disable.")
    parser.add_argument("--cooldown-minutes", type=float, default=15.0, help="Cooldown duration in minutes.")
    parser.add_argument("--max-consecutive-failures", type=int, default=10, help="Stop after N consecutive failures. Use 0 to disable.")
    parser.add_argument("--restart-browser-every", type=int, default=50, help="Restart Chromium after every N processed properties. Use 0 to disable.")
    parser.add_argument("--min-rating", type=float, default=4.0, help="Only process properties with rating >= this value.")
    parser.add_argument("--min-reviews", type=int, default=30, help="Only process properties with review count >= this value.")
    return parser.parse_args()


def query_for_loop(args: argparse.Namespace) -> dict[str, Any]:
    query = build_query(args)
    if not args.include_failed and not args.slug:
        # Avoid repeatedly picking documents currently being processed by another worker.
        existing = query.get("enrichment.image_status")
        if isinstance(existing, dict):
            excluded = set(existing.get("$nin") or [])
            excluded.add("processing")
            query["enrichment.image_status"] = {"$nin": sorted(excluded)}
        else:
            query["enrichment.image_status"] = {"$nin": ["failed", "no_images_found", "processing"]}

    return add_property_quality_filter(
        query,
        min_rating=args.min_rating,
        min_reviews=args.min_reviews,
    )


def quality_sort_stages() -> list[dict[str, Any]]:
    """Sort by the best available Google Maps quality signals.

    Property quality can be stored either at the root level or inside `source`.
    The aggregation computes a single comparable rating/review value from both
    locations so documents with `source.rating` are not unfairly placed below
    documents that only have root-level `rating`.
    """
    return [
        {
            "$addFields": {
                "_image_sort_rating": {
                    "$max": [
                        {"$ifNull": ["$rating", -1]},
                        {"$ifNull": ["$source.rating", -1]},
                    ]
                },
                "_image_sort_reviews": {
                    "$max": [
                        {"$ifNull": ["$user_ratings_total", -1]},
                        {"$ifNull": ["$source.user_ratings_total", -1]},
                    ]
                },
            }
        },
        {
            "$sort": {
                "_image_sort_rating": -1,
                "_image_sort_reviews": -1,
                "updated_at": 1,
                "_id": 1,
            }
        },
    ]


def next_pending_doc(collection: Collection, args: argparse.Namespace) -> dict[str, Any] | None:
    query = query_for_loop(args)
    cursor = collection.aggregate([
        {"$match": query},
        *quality_sort_stages(),
        {"$limit": 1},
    ])
    return next(cursor, None)


def sample_pending_docs(collection: Collection, args: argparse.Namespace, limit: int) -> list[dict[str, Any]]:
    """Return dry-run samples in the same priority order used by the runner."""
    return list(collection.aggregate([
        {"$match": query_for_loop(args)},
        *quality_sort_stages(),
        {"$limit": limit},
        {
            "$project": {
                "_id": 0,
                "slug": 1,
                "nama_tempat": 1,
                "rating": 1,
                "user_ratings_total": 1,
                "source.rating": 1,
                "source.user_ratings_total": 1,
                "images": 1,
                "enrichment.image_status": 1,
                "_image_sort_rating": 1,
                "_image_sort_reviews": 1,
            }
        },
    ]))


def count_pending(collection: Collection, args: argparse.Namespace) -> int:
    return collection.count_documents(query_for_loop(args))


def print_plan(args: argparse.Namespace, pending_count: int) -> None:
    print("\n=== LONG IMAGE FILL PLAN ===")
    print(f"DB: {args.db}.{args.collection}")
    print(f"Slug: {args.slug or '-'}")
    print(f"Limit: {'ALL pending' if args.limit == 0 else args.limit}")
    print(f"Pending matched docs: {pending_count}")
    print(f"Min rating: {args.min_rating}")
    print(f"Min reviews: {args.min_reviews}")
    print("Sort: highest rating first, then highest review count")
    print(f"Max photos: {args.max_photos}")
    print(f"Mode: {args.mode}")
    print(f"Delay: {args.delay_min}-{args.delay_max} seconds per property")
    print(f"Cooldown: every {args.cooldown_every} properties for {args.cooldown_minutes} minutes")
    print(f"Restart Chromium: every {args.restart_browser_every} processed properties")
    print(f"Max consecutive failures: {args.max_consecutive_failures}")
    print(f"S3 bucket: {s3_config()['bucket'] or 'missing'}")
    print(f"Apply: {args.apply}")


def confirm_or_exit(args: argparse.Namespace) -> None:
    if not args.apply:
        print("Dry-run only. Add --apply to scrape/upload/update MongoDB.")
        return
    if args.yes:
        return
    answer = input("Type IMAGES to continue: ").strip()
    if answer != "IMAGES":
        raise SystemExit("Aborted.")


async def launch_browser_page(playwright, args: argparse.Namespace):
    browser = await playwright.chromium.launch(
        headless=not args.headful,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-infobars",
            "--ignore-certificate-errors",
        ],
    )
    context = await browser.new_context(
        viewport={"width": 1920, "height": 1080},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        locale="en-US,en;q=0.9",
        timezone_id="Asia/Makassar",
    )
    page = await context.new_page()
    await bypass_antibot_signatures(page)
    return browser, context, page


async def close_browser_page(browser, context) -> None:
    try:
        if context:
            await context.close()
    except Exception as exc:
        logger.warning("Failed closing browser context cleanly: %s", exc)
    try:
        if browser:
            await browser.close()
    except Exception as exc:
        logger.warning("Failed closing browser cleanly: %s", exc)


async def restart_browser_page(playwright, args: argparse.Namespace, browser, context, reason: str):
    logger.info("Restarting Chromium: %s", reason)
    await close_browser_page(browser, context)
    await asyncio.sleep(3)
    return await launch_browser_page(playwright, args)


async def process_one(collection: Collection, page, doc: dict[str, Any], args: argparse.Namespace) -> bool:
    slug = doc.get("slug")
    name = property_name(doc)
    logger.info("Processing %s (%s)", name, slug)

    if has_images(doc) and not args.force:
        logger.info("Skipping because images already exist.")
        return True

    try:
        collection.update_one({"_id": doc["_id"]}, {"$set": {"enrichment.image_status": "processing"}})
        photo_urls, source_mode = await scrape_photos_for_property(page, doc, args.mode)
        if not photo_urls:
            logger.warning("No photos found for %s. Mode=%s", slug, source_mode)
            update_failure(collection, doc, "no_images_found", source_mode)
            return False

        logger.info("Found %s photo URLs. Uploading until %s images succeed. Source mode=%s", len(photo_urls), args.max_photos, source_mode)
        image_urls, attributions = await upload_photos_to_s3(doc, photo_urls, args.max_photos, source_mode)
        if not image_urls:
            update_failure(collection, doc, "failed", "download/upload returned zero images")
            return False

        update_success(collection, doc, image_urls, attributions, source_mode)
        logger.info("Updated MongoDB with %s images for %s", len(image_urls), slug)
        return True
    except Exception as exc:
        logger.exception("Failed processing %s", slug)
        update_failure(collection, doc, "failed", str(exc))
        return False


async def run(args: argparse.Namespace) -> None:
    if not args.mongo_uri:
        raise SystemExit("MONGO_URI is empty.")
    require_s3_for_apply(args)

    client = MongoClient(args.mongo_uri)
    client.admin.command("ping")
    collection = client[args.db][args.collection]
    pending = count_pending(collection, args)
    print_plan(args, pending)

    if not args.apply:
        samples = sample_pending_docs(
            collection,
            args,
            limit=min(args.limit if args.limit > 0 else 5, 5),
        )
        for sample in samples:
            print(sample)
        confirm_or_exit(args)
        return

    confirm_or_exit(args)

    max_to_process = pending if args.limit == 0 else min(args.limit, pending)
    processed = 0
    success_count = 0
    failure_count = 0
    consecutive_failures = 0

    async with async_playwright() as playwright:
        browser, context, page = await launch_browser_page(playwright, args)
        try:
            while processed < max_to_process:
                doc = next_pending_doc(collection, args)
                if not doc:
                    logger.info("No more pending properties.")
                    break

                processed += 1
                logger.info("--------------------------------------------------------------------------------")
                logger.info("[%s/%s] Pending before run: %s", processed, max_to_process, pending)
                ok = await process_one(collection, page, doc, args)

                if ok:
                    success_count += 1
                    consecutive_failures = 0
                else:
                    failure_count += 1
                    consecutive_failures += 1

                logger.info(
                    "Progress: processed=%s success=%s failed=%s consecutive_failures=%s",
                    processed,
                    success_count,
                    failure_count,
                    consecutive_failures,
                )

                if args.max_consecutive_failures > 0 and consecutive_failures >= args.max_consecutive_failures:
                    logger.error("Stopping because consecutive failures reached %s.", args.max_consecutive_failures)
                    break

                should_restart = (
                    args.restart_browser_every > 0
                    and processed % args.restart_browser_every == 0
                    and processed < max_to_process
                )
                if should_restart:
                    browser, context, page = await restart_browser_page(
                        playwright,
                        args,
                        browser,
                        context,
                        f"processed {processed} properties",
                    )

                if args.cooldown_every > 0 and processed % args.cooldown_every == 0 and processed < max_to_process:
                    cooldown_seconds = max(0, args.cooldown_minutes) * 60
                    logger.info("Cooldown after %s properties: sleeping %.1f minutes.", processed, args.cooldown_minutes)
                    await asyncio.sleep(cooldown_seconds)

                if processed < max_to_process:
                    delay = random.uniform(args.delay_min, args.delay_max)
                    logger.info("Sleeping %.1f seconds before next property...", delay)
                    await asyncio.sleep(delay)
        finally:
            await close_browser_page(browser, context)

    logger.info("DONE: processed=%s success=%s failed=%s", processed, success_count, failure_count)


def main() -> None:
    args = parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")