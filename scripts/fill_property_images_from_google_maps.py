#!/usr/bin/env python3
"""
Fill empty `properties.images` by scraping Google Maps photos, converting to WebP,
uploading to S3, and updating MongoDB.

Priority:
1. Owner / Pemilik photos
2. User-uploaded / All photos fallback
3. no_images_found status when nothing is available

Manual VPS examples:
    python scripts/fill_property_images_from_google_maps.py --slug alana-watersport-bali --max-photos 5 --apply
    python scripts/fill_property_images_from_google_maps.py --limit 20 --max-photos 5 --apply
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import os
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote_plus

import aiohttp
import boto3
from PIL import Image
from playwright.async_api import Page, async_playwright
from pymongo import MongoClient
from pymongo.collection import Collection

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MAX_PHOTOS = 5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("property_image_filler")


if sys.platform.startswith("win"):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def load_env_file() -> None:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def env_first(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value not in (None, ""):
            return value.strip()
    return default


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_args() -> argparse.Namespace:
    load_env_file()
    parser = argparse.ArgumentParser(
        description="Download Google Maps photos for MongoDB properties and upload to S3.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--mongo-uri", default=env_first("MONGO_URI"))
    parser.add_argument("--db", default=env_first("MONGO_DB_NAME", default="bro_dewata"))
    parser.add_argument("--collection", default="properties")
    parser.add_argument("--slug", default="", help="Process one property by slug.")
    parser.add_argument("--limit", type=int, default=10, help="Maximum properties to process when --slug is not used.")
    parser.add_argument("--max-photos", type=int, default=DEFAULT_MAX_PHOTOS, help="Maximum photos to upload per property.")
    parser.add_argument("--force", action="store_true", help="Reprocess properties even when images already exist.")
    parser.add_argument("--include-failed", action="store_true", help="Retry documents with enrichment.image_status=failed/no_images_found.")
    parser.add_argument("--status", default="", help="Optional source status filter, e.g. published or draft.")
    parser.add_argument("--mode", choices=["owner-first", "owner-only", "all-only"], default="owner-first")
    parser.add_argument("--headful", action="store_true", help="Run browser non-headless for debugging.")
    parser.add_argument("--apply", action="store_true", help="Write updates to MongoDB. Without this, dry-run only.")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation prompt.")
    parser.add_argument("--delay-min", type=float, default=3.0)
    parser.add_argument("--delay-max", type=float, default=6.0)
    return parser.parse_args()


def s3_config() -> dict[str, str]:
    return {
        "bucket": env_first("AWS_S3_BUCKET", "AWS_BUCKET_NAME"),
        "region": env_first("AWS_DEFAULT_REGION", "AWS_REGION", default="ap-southeast-1"),
        "prefix": env_first("AWS_S3_PATH_PREFIX", default="static/uploads/activity").strip("/"),
    }


def require_s3_for_apply(args: argparse.Namespace) -> None:
    cfg = s3_config()
    missing = []
    if not cfg["bucket"]:
        missing.append("AWS_S3_BUCKET or AWS_BUCKET_NAME")
    if not env_first("AWS_ACCESS_KEY_ID"):
        missing.append("AWS_ACCESS_KEY_ID")
    if not env_first("AWS_SECRET_ACCESS_KEY"):
        missing.append("AWS_SECRET_ACCESS_KEY")
    if args.apply and missing:
        raise SystemExit("Missing S3 env for --apply: " + ", ".join(missing))


def has_images(doc: dict[str, Any]) -> bool:
    images = doc.get("images")
    return isinstance(images, list) and len([item for item in images if item]) > 0


def build_query(args: argparse.Namespace) -> dict[str, Any]:
    query: dict[str, Any] = {}
    if args.slug:
        query["slug"] = args.slug
    else:
        if not args.force:
            query["$or"] = [
                {"images": {"$exists": False}},
                {"images": None},
                {"images": []},
                {"images.0": {"$exists": False}},
            ]
        if args.status:
            query["status"] = args.status
        if not args.include_failed:
            query["enrichment.image_status"] = {"$nin": ["failed", "no_images_found"]}
    return query


def property_name(doc: dict[str, Any]) -> str:
    return str(doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "").strip()


def property_address(doc: dict[str, Any]) -> str:
    alamat = doc.get("alamat") if isinstance(doc.get("alamat"), dict) else {}
    return str(
        alamat.get("alamat_lengkap")
        or ", ".join(part for part in [alamat.get("kecamatan"), alamat.get("kabupaten"), alamat.get("provinsi")] if part)
        or ""
    ).strip()


def google_maps_url(doc: dict[str, Any]) -> str:
    source = doc.get("source") if isinstance(doc.get("source"), dict) else {}
    url = source.get("google_maps_url") or doc.get("google_maps_url") or ""
    return str(url).strip()


def search_url_for_property(doc: dict[str, Any]) -> str:
    direct_url = google_maps_url(doc)
    if direct_url:
        return direct_url
    query = f"{property_name(doc)} {property_address(doc)}".strip()
    return f"https://www.google.com/maps/search/{quote_plus(query)}"


def safe_slug(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9\-_]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    return value or "property"


def high_res_google_photo_url(url: str) -> str:
    if url.startswith("//"):
        url = "https:" + url
    if "googleusercontent.com" in url or "ggpht.com" in url:
        url = re.sub(r"=[^=]+$", "=s0", url)
    return url


async def human_delay(min_sec: float = 1.0, max_sec: float = 3.0) -> None:
    await asyncio.sleep(random.uniform(min_sec, max_sec))


async def bypass_antibot_signatures(page: Page) -> None:
    await page.add_init_script(
        """
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        window.chrome = { runtime: {}, loadTimes: function() {}, csi: function() {}, app: {} };
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications' ?
            Promise.resolve({ state: Notification.permission }) :
            originalQuery(parameters)
        );
        Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        """
    )


async def dismiss_cookies_dialog(page: Page) -> None:
    selectors = [
        "form[action*='consent.google'] button",
        "button[aria-label*='Accept all']",
        "button[aria-label*='Setujui semua']",
        "button:has-text('Accept all')",
        "button:has-text('Setujui semua')",
    ]
    for selector in selectors:
        try:
            button = await page.query_selector(selector)
            if button and await button.is_visible():
                logger.info("Dismissing cookie consent...")
                await button.click()
                await human_delay(1.2, 2.5)
                return
        except Exception:
            continue


async def resolve_place_panel(page: Page) -> bool:
    try:
        await page.wait_for_selector('button[data-item-id="address"]', timeout=7000)
        return True
    except Exception:
        pass

    try:
        first_result = await page.query_selector('a[href*="/maps/place/"]')
        if first_result:
            logger.info("Opening first Google Maps result...")
            await first_result.click()
            await page.wait_for_selector('button[data-item-id="address"]', timeout=10000)
            await human_delay(1.5, 3.0)
            return True
    except Exception as exc:
        logger.warning("Could not resolve place panel: %s", exc)
    return False


async def open_photos_gallery(page: Page) -> bool:
    selectors = [
        'button[jsaction*="media.viewer"]',
        'button[data-item-id="photo"]',
        'button[aria-label*="Photo" i]',
        'button[aria-label*="Foto" i]',
        'button[aria-label*="All photos" i]',
        'button[aria-label*="Semua foto" i]',
    ]
    for selector in selectors:
        try:
            button = await page.query_selector(selector)
            if button and await button.is_visible():
                await button.scroll_into_view_if_needed()
                await human_delay(0.8, 1.8)
                await button.evaluate("node => node.click()")
                try:
                    await page.wait_for_selector('[role="tab"], div[style*="background-image"]', timeout=10000)
                except Exception:
                    pass
                await human_delay(2.0, 3.5)
                return True
        except Exception:
            continue

    try:
        buttons = await page.query_selector_all("button")
        for button in buttons:
            text = (await button.inner_text() or "").strip().lower()
            if text in {"photos", "foto", "all photos", "semua foto"}:
                await button.click()
                await human_delay(2.0, 3.5)
                return True
    except Exception:
        pass
    return False


async def find_photo_tabs(page: Page) -> tuple[Optional[Any], Optional[Any]]:
    owner_tab = None
    all_tab = None
    elements = []
    try:
        elements.extend(await page.query_selector_all('[role="tab"]'))
        elements.extend(await page.query_selector_all("button"))
    except Exception:
        return None, None

    seen = set()
    for element in elements:
        try:
            handle = await element.evaluate_handle("node => node")
            key = str(handle)
            if key in seen:
                continue
            seen.add(key)
            text = (await element.inner_text() or "").strip().lower()
            if not text:
                continue
            if any(term in text for term in ["owner", "pemilik", "oleh pemilik", "dari pemilik"]):
                owner_tab = element
            elif text in {"all", "semua", "all photos", "semua foto"}:
                all_tab = element
        except Exception:
            continue
    return owner_tab, all_tab


async def scroll_and_extract_photo_urls(page: Page) -> list[str]:
    try:
        await page.evaluate(
            """
            async () => {
                const dialog = document.querySelector('div[role="dialog"]') || document.body;
                const scrollables = Array.from(dialog.querySelectorAll('div')).filter(el => {
                    const style = window.getComputedStyle(el);
                    return el.scrollHeight > el.clientHeight && ['auto', 'scroll'].includes(style.overflowY);
                });
                const container = scrollables[0] || dialog;
                let lastHeight = 0;
                let stable = 0;
                for (let i = 0; i < 35; i++) {
                    container.scrollTo(0, container.scrollHeight);
                    await new Promise(r => setTimeout(r, 800 + Math.random() * 700));
                    if (container.scrollHeight === lastHeight) stable += 1;
                    else stable = 0;
                    lastHeight = container.scrollHeight;
                    if (stable >= 3) break;
                }
            }
            """
        )
    except Exception as exc:
        logger.warning("Gallery scroll warning: %s", exc)

    raw_urls = await page.evaluate(
        """
        () => {
            const gathered = [];
            document.querySelectorAll('div[style*="background-image"]').forEach(el => {
                const style = el.style.backgroundImage;
                const match = style && style.match(/url\("?([^"\)]+)"?\)/);
                if (match && match[1]) gathered.push(match[1]);
            });
            document.querySelectorAll('img').forEach(img => {
                if (img.src && (img.src.includes('googleusercontent.com') || img.src.includes('ggpht.com'))) {
                    gathered.push(img.src);
                }
            });
            return gathered;
        }
        """
    )

    seen = set()
    high_res_urls = []
    for url in raw_urls:
        clean = high_res_google_photo_url(url)
        if clean and clean not in seen:
            seen.add(clean)
            high_res_urls.append(clean)
    return high_res_urls


async def scrape_photos_for_property(page: Page, doc: dict[str, Any], mode: str) -> tuple[list[str], str]:
    url = search_url_for_property(doc)
    logger.info("Opening Google Maps: %s", url)
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    await human_delay(3.0, 5.0)
    await dismiss_cookies_dialog(page)

    if not await resolve_place_panel(page):
        return [], "failed_resolve_place"
    if not await open_photos_gallery(page):
        return [], "failed_open_gallery"

    owner_tab, all_tab = await find_photo_tabs(page)

    if mode in {"owner-first", "owner-only"} and owner_tab:
        try:
            logger.info("Trying Owner/Pemilik photos first...")
            await owner_tab.click()
            await human_delay(2.0, 4.0)
            owner_urls = await scroll_and_extract_photo_urls(page)
            if owner_urls:
                return owner_urls, "owner"
        except Exception as exc:
            logger.warning("Owner tab failed: %s", exc)

    if mode == "owner-only":
        return [], "owner_empty"

    try:
        if all_tab:
            logger.info("Falling back to All/Semua photos...")
            await all_tab.click()
            await human_delay(2.0, 4.0)
        all_urls = await scroll_and_extract_photo_urls(page)
        if all_urls:
            return all_urls, "user_uploaded"
    except Exception as exc:
        logger.warning("All photos fallback failed: %s", exc)

    return [], "no_images_found"


def s3_public_url(bucket: str, region: str, key: str) -> str:
    if region == "us-east-1":
        return f"https://{bucket}.s3.amazonaws.com/{key}"
    return f"https://{bucket}.s3.{region}.amazonaws.com/{key}"


def process_to_webp(image_bytes: bytes, quality: int = 80) -> bytes:
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")
    output = io.BytesIO()
    img.save(output, "WEBP", quality=quality)
    return output.getvalue()


async def download_upload_image(session: aiohttp.ClientSession, s3_client, url: str, key: str, bucket: str, region: str) -> Optional[str]:
    try:
        async with session.get(url, timeout=45) as response:
            if response.status != 200:
                logger.warning("Download failed HTTP %s: %s", response.status, url)
                return None
            raw = await response.read()
        loop = asyncio.get_running_loop()
        webp_bytes = await loop.run_in_executor(None, process_to_webp, raw)
        await loop.run_in_executor(
            None,
            lambda: s3_client.put_object(Bucket=bucket, Key=key, Body=webp_bytes, ContentType="image/webp"),
        )
        return s3_public_url(bucket, region, key)
    except Exception as exc:
        logger.warning("Image download/upload failed for %s: %s", key, exc)
        return None


async def upload_photos_to_s3(doc: dict[str, Any], urls: list[str], max_photos: int, source_mode: str) -> tuple[list[str], list[dict[str, Any]]]:
    cfg = s3_config()
    s3_client = boto3.client(
        "s3",
        aws_access_key_id=env_first("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=env_first("AWS_SECRET_ACCESS_KEY"),
        region_name=cfg["region"],
    )
    slug = safe_slug(str(doc.get("slug") or property_name(doc)))
    selected = urls[:max_photos]
    async with aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as session:
        tasks = []
        for index, url in enumerate(selected, start=1):
            key = f"{cfg['prefix']}/{slug}_{index}.webp".replace("//", "/")
            tasks.append(download_upload_image(session, s3_client, url, key, cfg["bucket"], cfg["region"]))
        results = await asyncio.gather(*tasks)

    image_urls = [item for item in results if item]
    attributions = [
        {
            "image_url": image_url,
            "source_mode": source_mode,
            "provider": "google_maps",
        }
        for image_url in image_urls
    ]
    return image_urls, attributions


def update_success(collection: Collection, doc: dict[str, Any], image_urls: list[str], attributions: list[dict[str, Any]], source_mode: str) -> None:
    collection.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "images": image_urls,
                "cover_url": image_urls[0] if image_urls else "",
                "image_attributions": attributions,
                "enrichment.image_status": "done",
                "enrichment.image_source_mode": source_mode,
                "enrichment.image_provider": "google_maps",
                "enrichment.image_count": len(image_urls),
                "enrichment.image_generated_at": now_utc(),
                "updated_at": now_utc(),
            },
            "$unset": {
                "enrichment.image_error": "",
            },
        },
    )


def update_failure(collection: Collection, doc: dict[str, Any], status: str, error: str = "") -> None:
    collection.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "images": [],
                "enrichment.image_status": status,
                "enrichment.image_error": error[:500] if error else "",
                "enrichment.image_provider": "google_maps",
                "enrichment.image_generated_at": now_utc(),
                "updated_at": now_utc(),
            }
        },
    )


def confirm_or_exit(args: argparse.Namespace, count: int) -> None:
    print("\n=== IMAGE FILL PLAN ===")
    print(f"DB: {args.db}.{args.collection}")
    print(f"Slug: {args.slug or '-'}")
    print(f"Limit: {args.limit}")
    print(f"Max photos: {args.max_photos}")
    print(f"Mode: {args.mode}")
    print(f"Apply: {args.apply}")
    print(f"Matched docs: {count}")
    print(f"S3 bucket: {s3_config()['bucket'] or 'missing'}")

    if not args.apply:
        print("Dry-run only. Add --apply to scrape/upload/update MongoDB.")
        return
    if args.yes:
        return
    answer = input("Type IMAGES to continue: ").strip()
    if answer != "IMAGES":
        raise SystemExit("Aborted.")


async def run(args: argparse.Namespace) -> None:
    if not args.mongo_uri:
        raise SystemExit("MONGO_URI is empty.")
    require_s3_for_apply(args)

    client = MongoClient(args.mongo_uri)
    client.admin.command("ping")
    collection = client[args.db][args.collection]
    query = build_query(args)
    total = collection.count_documents(query)
    confirm_or_exit(args, total)
    if not args.apply:
        samples = list(collection.find(query, {"_id": 0, "slug": 1, "nama_tempat": 1, "images": 1, "source.google_maps_url": 1}).limit(min(args.limit, 5)))
        for sample in samples:
            print(sample)
        return

    docs = list(collection.find(query).sort("updated_at", 1).limit(args.limit if not args.slug else 1))
    if not docs:
        logger.info("No properties to process.")
        return

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            headless=not args.headful,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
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

        for index, doc in enumerate(docs, start=1):
            slug = doc.get("slug")
            name = property_name(doc)
            logger.info("--------------------------------------------------------------------------------")
            logger.info("[%s/%s] Processing %s (%s)", index, len(docs), name, slug)

            if has_images(doc) and not args.force:
                logger.info("Skipping because images already exist.")
                continue

            try:
                photo_urls, source_mode = await scrape_photos_for_property(page, doc, args.mode)
                if not photo_urls:
                    logger.warning("No photos found for %s. Mode=%s", slug, source_mode)
                    update_failure(collection, doc, "no_images_found", source_mode)
                    continue

                logger.info("Found %s photo URLs. Uploading top %s. Source mode=%s", len(photo_urls), args.max_photos, source_mode)
                image_urls, attributions = await upload_photos_to_s3(doc, photo_urls, args.max_photos, source_mode)
                if not image_urls:
                    update_failure(collection, doc, "failed", "download/upload returned zero images")
                    continue

                update_success(collection, doc, image_urls, attributions, source_mode)
                logger.info("Updated MongoDB with %s images for %s", len(image_urls), slug)
            except Exception as exc:
                logger.exception("Failed processing %s", slug)
                update_failure(collection, doc, "failed", str(exc))
            finally:
                await human_delay(args.delay_min, args.delay_max)

        await context.close()
        await browser.close()

    logger.info("Done.")


def main() -> None:
    args = parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
