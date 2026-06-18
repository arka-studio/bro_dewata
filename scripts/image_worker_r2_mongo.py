#!/usr/bin/env python3
"""
Bro Dewata Image Worker: MongoDB properties -> Google Maps photos -> WebP -> Cloudflare R2

Key features:
- Reads pending documents from MongoDB collection `properties`
- Filters by source.rating and source.user_ratings_total
- Uses Playwright to collect Google Maps photo URLs
- Uses bounded image resolution instead of original =s0
- Streams downloads with hard source-size limit
- Resizes/converts to WebP with final-size limit
- Uploads directly to Cloudflare R2 through S3-compatible boto3 client
- Updates MongoDB lifecycle: pending -> processing -> completed/failed
- Restarts browser after N places to reduce Chromium memory growth

Run:
    python scripts/image_worker_r2_mongo.py

Dry run:
    DRY_RUN=true python scripts/image_worker_r2_mongo.py
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import random
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote_plus

import aiohttp
from PIL import Image
from playwright.async_api import Browser, BrowserContext, Page, async_playwright
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

try:
    import boto3
except ImportError:  # handled by validate_config()
    boto3 = None  # type: ignore[assignment]


# -----------------------------------------------------------------------------
# Console / logging
# -----------------------------------------------------------------------------

if sys.platform.startswith("win"):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("bro_dewata_image_worker")


# -----------------------------------------------------------------------------
# Env helpers
# -----------------------------------------------------------------------------


def load_dotenv(filepath: str = ".env") -> None:
    """Small .env loader without python-dotenv dependency."""
    if not os.path.exists(filepath):
        return

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip("'\"")
                if key and key not in os.environ:
                    os.environ[key] = value
        logger.info("🔑 Loaded environment variables from %s", filepath)
    except Exception as exc:
        logger.warning("⚠️ Failed to parse %s: %s", filepath, exc)


load_dotenv()


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return int(value)


def env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return float(value)


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------

DRY_RUN = env_bool("DRY_RUN", False)
HEADLESS = env_bool("PLAYWRIGHT_HEADLESS", True)

MONGODB_URI = os.environ.get("MONGODB_URI") or os.environ.get("MONGO_URI")
MONGODB_DB = os.environ.get("MONGODB_DB", "bro_dewata")
MONGODB_COLLECTION = os.environ.get("MONGODB_COLLECTION", "properties")

R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "")
R2_BUCKET = os.environ.get("R2_BUCKET", "")
R2_PUBLIC_BASE_URL = os.environ.get("R2_PUBLIC_BASE_URL", "").rstrip("/")
R2_PATH_PREFIX = os.environ.get("R2_PATH_PREFIX", "properties").strip("/")

MIN_RATING = env_float("MIN_RATING", 4.0)
MIN_REVIEWS = env_int("MIN_REVIEWS", 30)
IMAGE_BATCH_SIZE = env_int("IMAGE_BATCH_SIZE", 100)
MAX_IMAGES_PER_PLACE = env_int("MAX_IMAGES_PER_PLACE", 10)
IMAGE_DOWNLOAD_CONCURRENCY = env_int("IMAGE_DOWNLOAD_CONCURRENCY", 3)
RESTART_BROWSER_EVERY = env_int("RESTART_BROWSER_EVERY", 10)

MAX_SOURCE_IMAGE_MB = env_float("MAX_SOURCE_IMAGE_MB", 8.0)
MAX_SOURCE_IMAGE_BYTES = int(MAX_SOURCE_IMAGE_MB * 1024 * 1024)
MAX_WEBP_IMAGE_MB = env_float("MAX_WEBP_IMAGE_MB", 1.5)
MAX_WEBP_IMAGE_BYTES = int(MAX_WEBP_IMAGE_MB * 1024 * 1024)
MAX_IMAGE_DIMENSION = env_int("MAX_IMAGE_DIMENSION", 1600)
MAX_IMAGE_PIXELS = env_int("MAX_IMAGE_PIXELS", 10_000_000)
WEBP_QUALITY = env_int("WEBP_QUALITY", 80)
DOWNLOAD_CHUNK_SIZE = env_int("DOWNLOAD_CHUNK_SIZE", 256 * 1024)

# PIL guard against very large/decompression-bomb images.
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


# -----------------------------------------------------------------------------
# Validation / connections
# -----------------------------------------------------------------------------


def validate_config() -> None:
    if not MONGODB_URI:
        raise RuntimeError("Missing MONGODB_URI or MONGO_URI in .env")

    if IMAGE_DOWNLOAD_CONCURRENCY < 1:
        raise RuntimeError("IMAGE_DOWNLOAD_CONCURRENCY must be >= 1")

    if MAX_IMAGES_PER_PLACE < 1:
        raise RuntimeError("MAX_IMAGES_PER_PLACE must be >= 1")

    if RESTART_BROWSER_EVERY < 1:
        raise RuntimeError("RESTART_BROWSER_EVERY must be >= 1")

    if DRY_RUN:
        logger.info("🧪 DRY_RUN=true. MongoDB update and R2 upload will be skipped.")
        return

    missing_r2 = [
        name
        for name, value in {
            "R2_ACCOUNT_ID": R2_ACCOUNT_ID,
            "R2_ACCESS_KEY_ID": R2_ACCESS_KEY_ID,
            "R2_SECRET_ACCESS_KEY": R2_SECRET_ACCESS_KEY,
            "R2_BUCKET": R2_BUCKET,
            "R2_PUBLIC_BASE_URL": R2_PUBLIC_BASE_URL,
        }.items()
        if not value
    ]

    if missing_r2:
        raise RuntimeError("Missing required R2 env vars: " + ", ".join(missing_r2))

    if boto3 is None:
        raise RuntimeError("boto3 is not installed. Install with: pip install boto3")


def get_collection() -> Collection:
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=15_000)
    # Fail fast if URI/credential is wrong.
    client.admin.command("ping")
    logger.info("🍃 Connected to MongoDB database=%s collection=%s", MONGODB_DB, MONGODB_COLLECTION)
    return client[MONGODB_DB][MONGODB_COLLECTION]


def create_r2_client():
    if DRY_RUN:
        return None

    assert boto3 is not None
    endpoint_url = f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


# -----------------------------------------------------------------------------
# MongoDB query / lifecycle updates
# -----------------------------------------------------------------------------


def build_pending_image_query() -> Dict[str, Any]:
    """Use source.rating/source.user_ratings_total as the authoritative quality fields."""
    return {
        "$and": [
            {"mandatory_lock": {"$ne": True}},
            {"source.rating": {"$gte": MIN_RATING}},
            {"source.user_ratings_total": {"$gte": MIN_REVIEWS}},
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
            {
                "$or": [
                    {"enrichment.image_status": "pending"},
                    {"enrichment.image_status": {"$exists": False}},
                ]
            },
            {"slug": {"$exists": True, "$ne": ""}},
            {"nama_tempat": {"$exists": True, "$ne": ""}},
            {"alamat.alamat_lengkap": {"$exists": True, "$ne": ""}},
        ]
    }


def get_pending_properties(collection: Collection) -> List[Dict[str, Any]]:
    query = build_pending_image_query()
    cursor = (
        collection.find(query)
        .sort(
            [
                ("source.user_ratings_total", -1),
                ("source.rating", -1),
                ("created_at", 1),
            ]
        )
        .limit(IMAGE_BATCH_SIZE)
    )
    docs = list(cursor)
    logger.info(
        "📊 Pending documents: %d | filter: source.rating >= %.1f, source.user_ratings_total >= %d | batch=%d",
        len(docs),
        MIN_RATING,
        MIN_REVIEWS,
        IMAGE_BATCH_SIZE,
    )
    return docs


def mark_image_processing(collection: Collection, doc_id: Any) -> bool:
    if DRY_RUN:
        return True

    now = datetime.now(timezone.utc)
    try:
        result = collection.update_one(
            {
                "_id": doc_id,
                "$or": [
                    {"enrichment.image_status": "pending"},
                    {"enrichment.image_status": {"$exists": False}},
                ],
            },
            {
                "$set": {
                    "enrichment.image_status": "processing",
                    "enrichment.image_started_at": now,
                    "updated_at": now,
                }
            },
        )
        return result.matched_count == 1
    except PyMongoError as exc:
        logger.error("❌ Failed to mark document as processing: %s", exc)
        return False


def mark_image_success(
    collection: Collection,
    doc_id: Any,
    uploaded_urls: Sequence[str],
    r2_items: Sequence[Dict[str, Any]],
) -> None:
    if DRY_RUN:
        logger.info("🧪 DRY_RUN: would mark completed with %d images.", len(uploaded_urls))
        return

    now = datetime.now(timezone.utc)
    collection.update_one(
        {"_id": doc_id},
        {
            "$set": {
                "images": list(uploaded_urls),
                "cover_url": uploaded_urls[0] if uploaded_urls else "",
                "image_attributions": [],
                "enrichment.image_status": "completed",
                "enrichment.image_count": len(uploaded_urls),
                "enrichment.image_generated_at": now,
                "enrichment.image_provider": "cloudflare_r2",
                "enrichment.image_source_mode": "google_maps_playwright",
                "enrichment.image_r2_prefix": R2_PATH_PREFIX,
                "enrichment.image_items": list(r2_items),
                "updated_at": now,
            },
            "$unset": {
                "enrichment.image_error": "",
            },
        },
    )


def mark_image_failed(collection: Collection, doc_id: Any, error_message: str) -> None:
    if DRY_RUN:
        logger.info("🧪 DRY_RUN: would mark failed: %s", error_message)
        return

    now = datetime.now(timezone.utc)
    collection.update_one(
        {"_id": doc_id},
        {
            "$set": {
                "images": [],
                "cover_url": "",
                "enrichment.image_status": "failed",
                "enrichment.image_count": 0,
                "enrichment.image_generated_at": now,
                "enrichment.image_provider": "cloudflare_r2",
                "enrichment.image_source_mode": "google_maps_playwright",
                "enrichment.image_error": str(error_message)[:500],
                "updated_at": now,
            }
        },
    )


# -----------------------------------------------------------------------------
# Playwright helpers
# -----------------------------------------------------------------------------


async def human_delay(min_sec: float = 1.0, max_sec: float = 4.0) -> None:
    await asyncio.sleep(random.uniform(min_sec, max_sec))


async def prepare_page(page: Page) -> None:
    """Small browser init script retained from the existing worker behavior."""
    await page.add_init_script(
        """
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        window.chrome = window.chrome || { runtime: {} };
        Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        """
    )


async def dismiss_cookies_dialog(page: Page) -> None:
    consent_selectors = [
        "form[action*='consent.google'] button",
        "button[aria-label*='Accept all']",
        "button[aria-label*='Setujui semua']",
        "button:has-text('Accept all')",
        "button:has-text('Setujui semua')",
    ]

    for selector in consent_selectors:
        try:
            btn = await page.query_selector(selector)
            if btn and await btn.is_visible():
                logger.info("🍪 Dismissing cookie consent overlay...")
                await btn.click()
                await human_delay(1.5, 3.0)
                return
        except Exception:
            continue


async def launch_browser_context(playwright) -> Tuple[Browser, BrowserContext, Page]:
    browser = await playwright.chromium.launch(
        headless=HEADLESS,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-infobars",
            "--ignore-certificate-errors",
            "--disable-dev-shm-usage",
            "--disable-gpu",
        ],
    )

    context = await browser.new_context(
        viewport={"width": 1920, "height": 1080},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        locale="en-US,en;q=0.9",
        timezone_id="Asia/Makassar",
    )

    page = await context.new_page()
    await prepare_page(page)
    return browser, context, page


async def close_browser_context(browser: Optional[Browser], context: Optional[BrowserContext]) -> None:
    if context is not None:
        try:
            await context.close()
        except Exception as exc:
            logger.warning("⚠️ Failed to close context cleanly: %s", exc)

    if browser is not None:
        try:
            await browser.close()
        except Exception as exc:
            logger.warning("⚠️ Failed to close browser cleanly: %s", exc)


# -----------------------------------------------------------------------------
# Google Maps photo scraping
# -----------------------------------------------------------------------------


def make_safe_res(url: str, max_dimension: int = MAX_IMAGE_DIMENSION) -> str:
    """
    Converts Google photo URLs to bounded resolution.
    Avoids original =s0 images because they can be too large for small VPS workers.
    """
    if not url:
        return ""

    if url.startswith("//"):
        url = "https:" + url

    if "googleusercontent.com" in url or "ggpht.com" in url:
        url = re.sub(r"=[^=]+$", f"=w{max_dimension}-h{max_dimension}-k-no", url)

    return url


async def scrape_place_photos(
    page: Page,
    name: str,
    address: str,
    google_maps_url: Optional[str] = None,
) -> List[str]:
    """Navigate to Google Maps place, open gallery, prefer Owner/Pemilik tab, return bounded photo URLs."""
    if google_maps_url:
        nav_url = google_maps_url
    else:
        search_query = f"{name} {address}".strip()
        nav_url = f"https://www.google.com/maps/search/{quote_plus(search_query)}"

    logger.info("⏳ Navigating to Google Maps: %s", nav_url)
    try:
        await page.goto(nav_url, wait_until="domcontentloaded", timeout=60_000)
    except Exception as exc:
        logger.warning("⚠️ First navigation attempt failed: %s", exc)
        await page.goto(nav_url, wait_until="load", timeout=60_000)

    await human_delay(3.0, 5.0)
    await dismiss_cookies_dialog(page)

    # Resolve detail panel. If a search result list appears, click the first result.
    try:
        await page.wait_for_selector('button[data-item-id="address"]', timeout=7_000)
    except Exception:
        try:
            first_result = await page.query_selector('a[href*="/maps/place/"]')
            if first_result:
                logger.info("🎯 Clicking first search result...")
                await first_result.click()
                await page.wait_for_selector('button[data-item-id="address"]', timeout=10_000)
                await human_delay(1.5, 3.0)
            else:
                logger.warning("⚠️ Could not resolve Google Maps detail panel.")
                return []
        except Exception as exc:
            logger.warning("⚠️ Detail panel resolution failed: %s", exc)
            return []

    # Open photos/gallery viewer.
    photo_opened = False
    try:
        photo_btn = await page.query_selector('button[jsaction*="media.viewer"]')
        if not photo_btn:
            photo_btn = await page.query_selector('button[data-item-id="photo"]')
        if not photo_btn:
            photo_btn = await page.query_selector('button[aria-label*="Photo" i]')
        if not photo_btn:
            photo_btn = await page.query_selector('button[aria-label*="Foto" i]')

        if not photo_btn:
            for btn in await page.query_selector_all("button"):
                try:
                    text = (await btn.inner_text()).strip().lower()
                    if text in {"photos", "foto", "semua foto", "all photos"}:
                        photo_btn = btn
                        break
                except Exception:
                    continue

        if photo_btn:
            logger.info("📸 Opening photo gallery...")
            await photo_btn.scroll_into_view_if_needed()
            await asyncio.sleep(random.uniform(1.0, 2.0))
            await photo_btn.evaluate("node => node.click()")
            try:
                await page.wait_for_selector('button[role="tab"], [role="tab"]', state="visible", timeout=10_000)
            except Exception:
                await page.wait_for_selector('div[style*="background-image"]', state="visible", timeout=8_000)
            await human_delay(2.0, 4.0)
            photo_opened = True
    except Exception as exc:
        logger.warning("⚠️ Failed to open photo gallery: %s", exc)

    if not photo_opened:
        logger.warning("⚠️ Could not open photos gallery.")
        return []

    tabs: List[Any] = []
    try:
        tabs.extend(await page.query_selector_all('[role="tab"]'))
        tabs.extend(await page.query_selector_all("button"))
    except Exception as exc:
        logger.warning("⚠️ Failed to query tabs/buttons: %s", exc)

    owner_tab = None
    all_tab = None

    for tab in tabs:
        try:
            text = (await tab.inner_text()).strip().lower()
            if not text:
                continue
            if any(term in text for term in ["owner", "pemilik", "oleh pemilik", "dari pemilik"]):
                owner_tab = tab
            elif text in {"all", "semua", "all photos", "semua foto"}:
                all_tab = tab
        except Exception:
            continue

    async def scroll_and_extract() -> List[str]:
        logger.info("📜 Scrolling gallery to load photos...")
        try:
            await page.evaluate(
                """
                async () => {
                    const getScrollContainer = () => {
                        const dialog = document.querySelector('div[role="dialog"]');
                        if (!dialog) return null;
                        const scrollables = Array.from(dialog.querySelectorAll('div')).filter(el => {
                            const style = window.getComputedStyle(el);
                            return (el.scrollHeight > el.clientHeight) &&
                                   (style.overflowY === 'auto' || style.overflowY === 'scroll' || el.getAttribute('role') === 'feed');
                        });
                        return scrollables[0] || null;
                    };

                    const container = getScrollContainer();
                    if (!container) return;

                    let lastHeight = container.scrollHeight;
                    let noChangeCycles = 0;

                    for (let i = 0; i < 50; i++) {
                        container.scrollTo(0, container.scrollHeight);
                        await new Promise(r => setTimeout(r, 1000 + Math.random() * 800));

                        const newHeight = container.scrollHeight;
                        if (newHeight === lastHeight) {
                            noChangeCycles++;
                            if (noChangeCycles >= 3) break;
                        } else {
                            noChangeCycles = 0;
                            lastHeight = newHeight;
                        }
                    }
                }
                """
            )
        except Exception as exc:
            logger.warning("⚠️ Gallery scroll issue: %s", exc)

        raw_urls: List[str] = []
        try:
            raw_urls = await page.evaluate(
                """
                () => {
                    const gathered = [];
                    document.querySelectorAll('div[style*="background-image"]').forEach(el => {
                        const style = el.style.backgroundImage;
                        const match = style && style.match(/url\\("?([^"\\)]+)"?\\)/);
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
        except Exception as exc:
            logger.warning("⚠️ Failed to extract image URLs from DOM: %s", exc)

        seen = set()
        safe_urls: List[str] = []
        for raw in raw_urls:
            safe = make_safe_res(raw)
            if safe and safe not in seen:
                seen.add(safe)
                safe_urls.append(safe)

        logger.info("🔎 Extracted %d unique bounded photo URLs.", len(safe_urls))
        return safe_urls

    photo_urls: List[str] = []

    if owner_tab:
        try:
            logger.info("👥 Owner/Pemilik tab found. Selecting it...")
            await owner_tab.click()
            await human_delay(2.0, 4.0)
            photo_urls = await scroll_and_extract()
        except Exception as exc:
            logger.warning("⚠️ Owner tab processing failed: %s", exc)

    if not photo_urls:
        if owner_tab:
            logger.info("ℹ️ Owner tab returned no photos. Falling back to All/Semua.")
        else:
            logger.info("ℹ️ Owner tab not found. Falling back to All/Semua.")

        if all_tab:
            try:
                await all_tab.click()
                await human_delay(2.0, 4.0)
            except Exception as exc:
                logger.warning("⚠️ Failed to click All/Semua tab: %s", exc)

        photo_urls = await scroll_and_extract()

    return photo_urls


# -----------------------------------------------------------------------------
# Image download / conversion / R2 upload
# -----------------------------------------------------------------------------


def convert_to_webp_limited(img_bytes: bytes) -> Optional[Tuple[bytes, int, int]]:
    """Convert source bytes to WebP with pixel, dimension, and final-size limits."""
    try:
        img = Image.open(io.BytesIO(img_bytes))
        img.load()

        width, height = img.size
        total_pixels = width * height
        if total_pixels > MAX_IMAGE_PIXELS:
            logger.warning("⚠️ Skipping image with too many pixels: %dx%d", width, height)
            return None

        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGB")

        if max(img.size) > MAX_IMAGE_DIMENSION:
            img.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

        output = io.BytesIO()
        img.save(output, "WEBP", quality=WEBP_QUALITY, method=6)
        webp_bytes = output.getvalue()

        if len(webp_bytes) > MAX_WEBP_IMAGE_BYTES:
            logger.warning(
                "⚠️ Skipping WebP output: %.2f MB > %.2f MB",
                len(webp_bytes) / 1024 / 1024,
                MAX_WEBP_IMAGE_MB,
            )
            return None

        final_width, final_height = img.size
        return webp_bytes, final_width, final_height
    except Exception as exc:
        logger.warning("⚠️ Image conversion failed: %s", exc)
        return None


async def download_source_image_limited(session: aiohttp.ClientSession, url: str) -> Optional[bytes]:
    """Download source image with Content-Length and streaming hard limit."""
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=45)) as response:
            if response.status != 200:
                logger.warning("⚠️ Image HTTP status %d: %s", response.status, url)
                return None

            content_type = response.headers.get("Content-Type", "").lower()
            if content_type and not content_type.startswith("image/"):
                logger.warning("⚠️ Skipping non-image content type %s: %s", content_type, url)
                return None

            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    length_int = int(content_length)
                    if length_int > MAX_SOURCE_IMAGE_BYTES:
                        logger.warning(
                            "⚠️ Skipping large source image before download: %.2f MB > %.2f MB",
                            length_int / 1024 / 1024,
                            MAX_SOURCE_IMAGE_MB,
                        )
                        return None
                except ValueError:
                    pass

            chunks: List[bytes] = []
            total_size = 0
            async for chunk in response.content.iter_chunked(DOWNLOAD_CHUNK_SIZE):
                total_size += len(chunk)
                if total_size > MAX_SOURCE_IMAGE_BYTES:
                    logger.warning(
                        "⚠️ Aborting image download: exceeded %.2f MB | %s",
                        MAX_SOURCE_IMAGE_MB,
                        url,
                    )
                    return None
                chunks.append(chunk)

            return b"".join(chunks)
    except Exception as exc:
        logger.warning("⚠️ Image download failed: %s | %s", exc, url)
        return None


def build_r2_key(slug: str, position: int) -> str:
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", slug.strip()).strip("-").lower()
    if not safe_slug:
        safe_slug = "property"
    return f"{R2_PATH_PREFIX}/{safe_slug}/{position}.webp".replace("//", "/")


def upload_webp_to_r2(r2_client: Any, key: str, webp_bytes: bytes) -> str:
    if DRY_RUN:
        return f"{R2_PUBLIC_BASE_URL}/{key}"

    r2_client.put_object(
        Bucket=R2_BUCKET,
        Key=key,
        Body=webp_bytes,
        ContentType="image/webp",
        CacheControl="public, max-age=31536000, immutable",
    )
    return f"{R2_PUBLIC_BASE_URL}/{key}"


async def process_one_photo(
    session: aiohttp.ClientSession,
    r2_client: Any,
    semaphore: asyncio.Semaphore,
    slug: str,
    position: int,
    source_url: str,
) -> Optional[Dict[str, Any]]:
    async with semaphore:
        source_bytes = await download_source_image_limited(session, source_url)
        if not source_bytes:
            return None

        loop = asyncio.get_running_loop()
        converted = await loop.run_in_executor(None, convert_to_webp_limited, source_bytes)
        if not converted:
            return None

        webp_bytes, width, height = converted
        key = build_r2_key(slug, position)

        if DRY_RUN:
            public_url = f"{R2_PUBLIC_BASE_URL or 'https://example-r2-domain.test'}/{key}"
        else:
            public_url = await loop.run_in_executor(None, upload_webp_to_r2, r2_client, key, webp_bytes)

        logger.info("☁️ Uploaded image %d -> %s", position, public_url)
        return {
            "url": public_url,
            "r2_key": key,
            "position": position,
            "width": width,
            "height": height,
            "size_bytes": len(webp_bytes),
            "mime_type": "image/webp",
            "source": "google_maps_playwright",
        }


async def download_convert_upload_images(
    session: aiohttp.ClientSession,
    r2_client: Any,
    slug: str,
    photo_urls: Sequence[str],
) -> List[Dict[str, Any]]:
    selected_urls = list(photo_urls[:MAX_IMAGES_PER_PLACE])
    semaphore = asyncio.Semaphore(IMAGE_DOWNLOAD_CONCURRENCY)

    tasks = [
        process_one_photo(
            session=session,
            r2_client=r2_client,
            semaphore=semaphore,
            slug=slug,
            position=index,
            source_url=url,
        )
        for index, url in enumerate(selected_urls, start=1)
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)
    items: List[Dict[str, Any]] = []
    for result in results:
        if isinstance(result, Exception):
            logger.warning("⚠️ Photo task raised exception: %s", result)
            continue
        if result:
            items.append(result)

    items.sort(key=lambda item: item["position"])
    return items


# -----------------------------------------------------------------------------
# Main worker
# -----------------------------------------------------------------------------


def get_doc_value(doc: Dict[str, Any], dotted_path: str, default: Any = None) -> Any:
    current: Any = doc
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


async def process_property(
    collection: Collection,
    page: Page,
    session: aiohttp.ClientSession,
    r2_client: Any,
    doc: Dict[str, Any],
) -> None:
    doc_id = doc["_id"]
    slug = str(doc.get("slug") or "").strip()
    name = str(doc.get("nama_tempat") or doc.get("name") or "").strip()
    address = str(get_doc_value(doc, "alamat.alamat_lengkap", "") or "").strip()
    google_maps_url = get_doc_value(doc, "source.google_maps_url", None)

    rating = get_doc_value(doc, "source.rating", None)
    reviews = get_doc_value(doc, "source.user_ratings_total", None)

    logger.info("--------------------------------------------------------------------------------")
    logger.info("🚀 Processing: %s | slug=%s | rating=%s | reviews=%s", name, slug, rating, reviews)

    if not slug or not name or not address:
        mark_image_failed(collection, doc_id, "Missing slug/name/address")
        return

    if not mark_image_processing(collection, doc_id):
        logger.warning("⚠️ Skipping because document is no longer pending: %s", doc_id)
        return

    try:
        photo_urls = await scrape_place_photos(
            page=page,
            name=name,
            address=address,
            google_maps_url=str(google_maps_url) if google_maps_url else None,
        )

        if not photo_urls:
            mark_image_failed(collection, doc_id, "No photo URLs found")
            return

        logger.info(
            "📥 Found %d photo URLs. Processing top %d with concurrency=%d...",
            len(photo_urls),
            min(len(photo_urls), MAX_IMAGES_PER_PLACE),
            IMAGE_DOWNLOAD_CONCURRENCY,
        )

        if DRY_RUN:
            logger.info("🧪 DRY_RUN: skipping download/upload/update for %s", slug)
            return

        r2_items = await download_convert_upload_images(
            session=session,
            r2_client=r2_client,
            slug=slug,
            photo_urls=photo_urls,
        )

        uploaded_urls = [item["url"] for item in r2_items]
        if not uploaded_urls:
            mark_image_failed(collection, doc_id, "Photos found but no image passed download/convert/upload limits")
            return

        mark_image_success(collection, doc_id, uploaded_urls, r2_items)
        logger.info("✅ Completed %s: %d images uploaded.", slug, len(uploaded_urls))

    except Exception as exc:
        logger.exception("💥 Failed processing %s: %s", slug, exc)
        mark_image_failed(collection, doc_id, str(exc))


async def main() -> None:
    validate_config()

    logger.info("================================================================================")
    logger.info("🚀 Bro Dewata image worker starting...")
    logger.info(
        "⚙️ Config: batch=%d | restart_every=%d | max_images=%d | download_concurrency=%d | source<=%.2fMB | webp<=%.2fMB | max_dim=%d",
        IMAGE_BATCH_SIZE,
        RESTART_BROWSER_EVERY,
        MAX_IMAGES_PER_PLACE,
        IMAGE_DOWNLOAD_CONCURRENCY,
        MAX_SOURCE_IMAGE_MB,
        MAX_WEBP_IMAGE_MB,
        MAX_IMAGE_DIMENSION,
    )

    collection = get_collection()
    pending_docs = get_pending_properties(collection)
    if not pending_docs:
        logger.info("🎉 No pending image documents found.")
        return

    r2_client = create_r2_client()

    browser: Optional[Browser] = None
    context: Optional[BrowserContext] = None
    page: Optional[Page] = None

    async with async_playwright() as playwright:
        browser, context, page = await launch_browser_context(playwright)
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
            for index, doc in enumerate(pending_docs, start=1):
                if index > 1 and (index - 1) % RESTART_BROWSER_EVERY == 0:
                    logger.info("♻️ Restarting browser after %d processed documents...", index - 1)
                    await close_browser_context(browser, context)
                    await human_delay(3.0, 6.0)
                    browser, context, page = await launch_browser_context(playwright)
                    logger.info("✅ Fresh Playwright browser session started.")

                assert page is not None
                logger.info("📌 Batch item %d/%d", index, len(pending_docs))
                await process_property(collection, page, session, r2_client, doc)
                await human_delay(3.0, 7.0)

        await close_browser_context(browser, context)

    logger.info("================================================================================")
    logger.info("🎉 Image worker completed.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("🚫 Interrupted by user. Exiting gracefully.")
    except Exception as exc:
        logger.critical("💥 Fatal error: %s", exc)
        raise
