from __future__ import annotations

import asyncio
import copy
import logging
import random
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.home_category_filters import excluded_home_category_values, is_excluded_home_category

logger = logging.getLogger(__name__)
router = admin_packages.router

templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

HOME_TITLE = "Bro Dewata - Bali Experiences, Tours, Transport & Destinations"
HOME_DESCRIPTION = (
    "Discover Bali experiences, private transport, destinations, and curated travel packages with Bro Dewata."
)

_CACHE_TTL_SECONDS = 120
_QUERY_TIMEOUT_SECONDS = 5.0
_MIN_SECTION_RESPONSE_SECONDS = 0.85
_DESTINATION_MIN_RATING = 4.0
_DESTINATION_MIN_REVIEWS = 30
_section_cache: dict[str, tuple[float, Any]] = {}


def _image_url(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def _label(value: str | None, fallback: str = "Experience") -> str:
    if not value:
        return fallback
    return str(value).replace("_", " ").replace("-", " ").title()


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _property_rating(doc: dict[str, Any]) -> float:
    rating = _to_float(doc.get("rating"), 0.0)
    if rating > 0:
        return rating
    source = doc.get("source") or {}
    return _to_float(source.get("rating"), 0.0)


def _property_review_count(doc: dict[str, Any]) -> int:
    for key in ["user_ratings_total", "user_rating_count", "reviews", "review_count"]:
        count = _to_int(doc.get(key), 0)
        if count > 0:
            return count

    source = doc.get("source") or {}
    for key in ["user_ratings_total", "user_rating_count", "reviews", "review_count"]:
        count = _to_int(source.get(key), 0)
        if count > 0:
            return count

    return 0


def _cover_image(doc: dict[str, Any]) -> str | None:
    cover = doc.get("cover_url")
    if cover:
        return cover

    images = doc.get("images") or []
    if isinstance(images, list) and images and images[0]:
        return images[0]

    return None


def _local_image_exists(path: str) -> bool:
    if not path:
        return False

    clean_path = str(path).split("?", 1)[0].strip()
    if not clean_path:
        return False

    if clean_path.startswith(("http://", "https://")):
        return True

    candidates: list[Path] = []
    if clean_path.startswith("/static/"):
        candidates.append(Path(clean_path.lstrip("/")))
    elif clean_path.startswith("static/"):
        candidates.append(Path(clean_path))
    elif clean_path.startswith("/uploads/"):
        candidates.append(Path("static") / clean_path.lstrip("/"))
    elif clean_path.startswith("uploads/"):
        candidates.append(Path("static") / clean_path)
    elif clean_path.startswith("/"):
        candidates.append(Path(clean_path.lstrip("/")))
    else:
        candidates.append(Path(clean_path))
        candidates.append(Path("static") / clean_path)

    return any(candidate.exists() for candidate in candidates)


def _destination_image(doc: dict[str, Any]) -> str | None:
    image = _cover_image(doc)
    if not image:
        return None
    if not _local_image_exists(str(image)):
        return None
    return str(image)


def _price_from_tier(tier: dict[str, Any]) -> float | None:
    pricing = tier.get("pricing") or {}
    distance = pricing.get("distance") or {}
    hourly = pricing.get("hourly") or {}

    for value in [
        distance.get("min_charge"),
        distance.get("base_price"),
        hourly.get("price_6h"),
        hourly.get("price_10h"),
        hourly.get("price_12h"),
    ]:
        try:
            if value and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue

    return None


def _destination_stats_query_filter() -> dict[str, Any]:
    return {
        "is_published": {"$ne": False},
        "tipe_produk": {"$nin": [None, "", *excluded_home_category_values()]},
        "$and": [
            {
                "$or": [
                    {"rating": {"$gte": _DESTINATION_MIN_RATING}},
                    {"source.rating": {"$gte": _DESTINATION_MIN_RATING}},
                ]
            },
            {
                "$or": [
                    {"user_ratings_total": {"$gte": _DESTINATION_MIN_REVIEWS}},
                    {"user_rating_count": {"$gte": _DESTINATION_MIN_REVIEWS}},
                    {"reviews": {"$gte": _DESTINATION_MIN_REVIEWS}},
                    {"review_count": {"$gte": _DESTINATION_MIN_REVIEWS}},
                    {"source.user_ratings_total": {"$gte": _DESTINATION_MIN_REVIEWS}},
                    {"source.user_rating_count": {"$gte": _DESTINATION_MIN_REVIEWS}},
                    {"source.reviews": {"$gte": _DESTINATION_MIN_REVIEWS}},
                    {"source.review_count": {"$gte": _DESTINATION_MIN_REVIEWS}},
                ]
            },
        ],
    }


def _random_cached_destination_image() -> str | None:
    cached = _section_cache.get("destinations_v10") or _section_cache.get("destinations_v8") or _section_cache.get("destinations_v7")
    if not cached:
        return None

    destinations = cached[1] or []
    images = [item.get("image") for item in destinations[:6] if isinstance(item, dict) and item.get("image")]

    if not images:
        return None

    return random.choice(images)


async def _with_timeout(awaitable: Awaitable[Any], label: str, default: Any) -> Any:
    try:
        return await asyncio.wait_for(awaitable, timeout=_QUERY_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        logger.warning(
            "Homepage dynamic section query timed out after %.1fs: %s",
            _QUERY_TIMEOUT_SECONDS,
            label,
        )
        return default
    except Exception:
        logger.exception("Homepage dynamic section query failed: %s", label)
        return default


async def _cached(cache_key: str, loader: Callable[[], Awaitable[Any]]) -> Any:
    now = time.monotonic()
    cached = _section_cache.get(cache_key)

    if cached and now - cached[0] <= _CACHE_TTL_SECONDS:
        return copy.deepcopy(cached[1])

    data = await loader()
    _section_cache[cache_key] = (now, copy.deepcopy(data))
    return data


async def _hold_for_visible_shimmer(started_at: float) -> None:
    elapsed = time.monotonic() - started_at
    remaining = _MIN_SECTION_RESPONSE_SECONDS - elapsed

    if remaining > 0:
        await asyncio.sleep(remaining)


async def _load_categories(limit: int = 8) -> list[dict[str, Any]]:
    async def query() -> list[dict[str, Any]]:
        cursor = (
            get_collection("properties")
            .find(
                {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}},
                {"tipe_produk": 1},
            )
            .sort("updated_at", -1)
            .limit(240)
        )
        return await cursor.to_list(length=240)

    docs = await _with_timeout(query(), "home.categories", [])
    categories: list[dict[str, Any]] = []
    seen: set[str] = set()

    for doc in docs:
        category = str(doc.get("tipe_produk") or "").strip()
        if not category or category in seen or is_excluded_home_category(category):
            continue

        seen.add(category)
        categories.append(
            {
                "id": category,
                "label": _label(category),
                "description": f"Explore {_label(category)} experiences in Bali.",
            }
        )

        if len(categories) >= limit:
            break

    return categories


async def _load_transport_tiers(limit: int = 6) -> list[dict[str, Any]]:
    async def query() -> list[dict[str, Any]]:
        cursor = (
            get_collection("master_tiers")
            .find({"is_active": {"$ne": False}})
            .sort("sort_order", 1)
            .limit(limit)
        )
        return await cursor.to_list(length=limit)

    tiers = await _with_timeout(query(), "home.transport_tiers", [])
    manual_order = ["standard", "premium", "luxury", "minibus"]

    def sort_key(tier: dict[str, Any]) -> tuple[int, Any]:
        if tier.get("sort_order") is not None:
            return (0, tier.get("sort_order"))

        tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("_id") or "").lower()
        if tier_id in manual_order:
            return (1, manual_order.index(tier_id))

        return (2, tier_id)

    tiers.sort(key=sort_key)
    experiences: list[dict[str, Any]] = []

    for tier in tiers:
        tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("_id") or "standard").lower()
        pricing = tier.get("pricing") or {}

        experiences.append(
            {
                "name": tier.get("label") or tier_id.title(),
                "slug": tier_id,
                "category": tier.get("label") or "Transport",
                "location": "Bali",
                "description": tier.get("description") or "Private transport unit for Bali trips.",
                "image": _image_url(tier.get("cover_url")),
                "currency": pricing.get("currency") or "IDR",
                "price": _price_from_tier(tier),
                "href": f"/transportation?tier={tier_id}",
            }
        )

    return experiences


async def _load_destinations(limit: int = 6) -> list[dict[str, Any]]:
    """Load Popular Destinations with the previously stable per-category strategy.

    Do not use this loader for hero/stat counting. Hero only reuses the cached
    result from this function after the section has already loaded.
    """

    categories = await _load_categories(limit=max(limit * 4, 16))

    if not categories:
        return []

    projection = {
        "slug": 1,
        "nama_tempat": 1,
        "name": 1,
        "tipe_produk": 1,
        "alamat": 1,
        "cover_url": 1,
        "images": 1,
        "rating": 1,
        "user_ratings_total": 1,
        "user_rating_count": 1,
        "reviews": 1,
        "review_count": 1,
        "source.rating": 1,
        "source.user_ratings_total": 1,
        "source.user_rating_count": 1,
        "source.reviews": 1,
        "source.review_count": 1,
    }

    collection = get_collection("properties")

    async def safe_to_list(cursor: Any, length: int, label: str) -> list[dict[str, Any]]:
        try:
            try:
                cursor = cursor.max_time_ms(1500)
            except AttributeError:
                pass
            return await asyncio.wait_for(cursor.to_list(length=length), timeout=2.0)
        except asyncio.TimeoutError:
            logger.debug("Homepage destination candidate query skipped because it was slow: %s", label)
            return []
        except Exception:
            logger.exception("Homepage destination candidate query failed: %s", label)
            return []

    def stable_name(doc: dict[str, Any]) -> str:
        return str(doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "").lower()

    def doc_score(doc: dict[str, Any]) -> tuple[float, int, str]:
        rating = _property_rating(doc)
        reviews = _property_review_count(doc)
        return (rating, reviews, stable_name(doc))

    def to_destination_card(doc: dict[str, Any], category_id: str, category_label: str) -> dict[str, Any]:
        category_slug = category_id.replace("_", "-")
        place_name = doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or category_label
        rating = _property_rating(doc)
        reviews = _property_review_count(doc)
        image = _destination_image(doc)

        if rating > 0 and reviews > 0:
            badge = f"★ {rating:.1f} · {reviews} reviews"
        elif rating > 0:
            badge = f"★ {rating:.1f}"
        elif reviews > 0:
            badge = f"{reviews} reviews"
        else:
            badge = "Popular"

        return {
            "name": category_label,
            "slug": None,
            "category": badge,
            "location": f"Top pick: {place_name}",
            "image": _image_url(image),
            "href": f"/destinations/{category_slug}",
            "price": None,
            "currency": "IDR",
            "rating": rating,
            "reviews": reviews,
        }

    async def best_card_for_category(category: dict[str, Any]) -> dict[str, Any] | None:
        category_id = str(category.get("id") or "").strip()
        category_label = str(category.get("label") or _label(category_id, "Destination"))

        if not category_id or is_excluded_home_category(category_id) or is_excluded_home_category(category_label):
            return None

        image_filter = {
            "is_published": {"$ne": False},
            "tipe_produk": category_id,
            "$or": [
                {"cover_url": {"$nin": [None, ""]}},
                {"images.0": {"$exists": True}},
            ],
        }

        direct_rating_cursor = (
            collection.find(image_filter, projection)
            .sort([("rating", -1), ("user_ratings_total", -1), ("user_rating_count", -1)])
            .limit(16)
        )
        source_rating_cursor = (
            collection.find(image_filter, projection)
            .sort([
                ("source.rating", -1),
                ("source.user_ratings_total", -1),
                ("source.user_rating_count", -1),
            ])
            .limit(16)
        )

        direct_docs, source_docs = await asyncio.gather(
            safe_to_list(direct_rating_cursor, 16, f"{category_id}.rating_image"),
            safe_to_list(source_rating_cursor, 16, f"{category_id}.source_rating_image"),
        )

        candidates = [
            doc
            for doc in [*direct_docs, *source_docs]
            if _destination_image(doc)
            and _property_rating(doc) >= _DESTINATION_MIN_RATING
            and _property_review_count(doc) >= _DESTINATION_MIN_REVIEWS
        ]

        if not candidates:
            logger.info("[Home Progressive Destinations] skip category without qualifying image: %s", category_id)
            return None

        best_doc = max(candidates, key=doc_score)
        return to_destination_card(best_doc, category_id, category_label)

    cards = await asyncio.gather(*(best_card_for_category(category) for category in categories))
    destinations = [card for card in cards if card and card.get("image")]
    destinations.sort(
        key=lambda item: (
            _to_float(item.get("rating"), 0.0),
            _to_int(item.get("reviews"), 0),
            str(item.get("name") or "").lower(),
        ),
        reverse=True,
    )

    logger.info(
        "[Home Progressive Destinations] selected_categories_with_images=%s",
        [
            {
                "category": item["name"],
                "rating": item.get("rating"),
                "reviews": item.get("reviews"),
                "badge": item.get("category"),
                "image": item.get("image"),
            }
            for item in destinations[:limit]
        ],
    )

    return destinations[:limit]


async def _load_packages(limit: int = 4) -> list[dict[str, Any]]:
    async def query() -> list[dict[str, Any]]:
        cursor = (
            get_collection("packages")
            .find(
                {"is_published": {"$ne": False}, "is_route_valid": True},
                {
                    "name": 1,
                    "slug": 1,
                    "category_id": 1,
                    "package_area": 1,
                    "cover_url": 1,
                    "pricing_preview": 1,
                },
            )
            .sort("updated_at", -1)
            .limit(limit)
        )
        return await cursor.to_list(length=limit)

    package_docs = await _with_timeout(query(), "home.packages", [])
    packages: list[dict[str, Any]] = []

    for package in package_docs:
        preview = package.get("pricing_preview") or {}

        packages.append(
            {
                "name": package.get("name") or "Curated Package",
                "slug": package.get("slug"),
                "category": _label(package.get("category_id"), "Package"),
                "location": _label(package.get("package_area"), "Bali"),
                "image": _image_url(package.get("cover_url")),
                "currency": preview.get("currency", "IDR"),
                "price": preview.get("estimated_total_for_2_adult")
                or preview.get("estimated_total_2_adults")
                or preview.get("unit_total"),
                "href": f"/products?category_id={package.get('category_id') or 'tour-package'}",
            }
        )

    return packages


async def _count_documents(collection_name: str, query_filter: dict[str, Any]) -> int:
    async def query() -> int:
        return await get_collection(collection_name).count_documents(query_filter, maxTimeMS=3500)

    return await _with_timeout(query(), f"home.stats.{collection_name}", 0)


async def _count_filtered_destination_properties() -> int:
    total = await _count_documents("properties", _destination_stats_query_filter())
    logger.info("[Home Stats] filtered_destinations=%d", total)
    return total


async def _load_stats() -> dict[str, int]:
    experiences, destinations, packages = await asyncio.gather(
        _count_documents("products", {"is_published": {"$ne": False}}),
        _count_filtered_destination_properties(),
        _count_documents("packages", {"is_published": {"$ne": False}, "is_route_valid": True}),
    )

    return {
        "experiences": experiences,
        "destinations": destinations,
        "packages": packages,
    }


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def fast_home_page(request: Request):
    context = {
        "request": request,
        "title": HOME_TITLE,
        "description": HOME_DESCRIPTION,
        "hero_image": _random_cached_destination_image(),
        "progressive_home": True,
    }
    return templates.TemplateResponse("public/home.html", context)


@router.get("/home/sections/{section_name}", response_class=HTMLResponse, tags=["Pages"])
async def home_dynamic_section(section_name: str, request: Request):
    started_at = time.monotonic()
    normalized_section = section_name.strip().lower()
    context: dict[str, Any] = {
        "request": request,
        "section": normalized_section,
    }

    if normalized_section == "stats":
        context["stats"] = await _cached("stats_v6", _load_stats)
    elif normalized_section == "categories":
        context["categories"] = await _cached("categories_v2", _load_categories)
    elif normalized_section == "transport":
        context["experiences"] = await _cached("transport", _load_transport_tiers)
    elif normalized_section == "destinations":
        context["destinations"] = await _cached("destinations_v10", _load_destinations)
    elif normalized_section == "packages":
        context["packages"] = await _cached("packages", _load_packages)
    else:
        return HTMLResponse(
            content='<div class="card-copy">Unknown homepage section.</div>',
            status_code=404,
        )

    await _hold_for_visible_shimmer(started_at)

    response = templates.TemplateResponse("public/partials/home_section.html", context)
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response
