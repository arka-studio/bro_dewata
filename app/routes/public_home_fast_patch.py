from __future__ import annotations

import asyncio
import copy
import logging
import time
from typing import Any, Awaitable, Callable

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages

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
    """Keep the skeleton visible briefly when DB/cache responses are very fast."""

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
            .limit(120)
        )
        return await cursor.to_list(length=120)

    docs = await _with_timeout(query(), "home.categories", [])
    categories: list[dict[str, Any]] = []
    seen: set[str] = set()

    for doc in docs:
        category = str(doc.get("tipe_produk") or "").strip()
        if not category or category in seen:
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
    async def query() -> list[dict[str, Any]]:
        # Keep this query intentionally light. Sorting a large properties
        # collection in MongoDB can exceed the homepage section timeout.
        cursor = (
            get_collection("properties")
            .find(
                {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}},
                {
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
                    "updated_at": 1,
                    "created_at": 1,
                },
            )
            .limit(240)
        )
        return await cursor.to_list(length=240)

    docs = await _with_timeout(query(), "home.destinations", [])

    def timestamp_score(doc: dict[str, Any]) -> float:
        timestamp = doc.get("updated_at") or doc.get("created_at")
        try:
            return float(timestamp.timestamp())
        except AttributeError:
            return 0.0

    def doc_key(doc: dict[str, Any]) -> str:
        return str(doc.get("slug") or doc.get("_id") or doc.get("nama_tempat") or doc.get("name") or id(doc))

    def doc_score(doc: dict[str, Any]) -> tuple[int, int, float, float]:
        image = 1 if _cover_image(doc) else 0
        reviews = _property_review_count(doc)
        rating = _property_rating(doc)
        return (image, reviews, rating, timestamp_score(doc))

    def to_destination_card(doc: dict[str, Any]) -> dict[str, Any]:
        category = str(doc.get("tipe_produk") or "destination").strip() or "destination"
        category_slug = category.replace("_", "-")
        slug = doc.get("slug")
        address = doc.get("alamat") or {}

        return {
            "name": doc.get("nama_tempat") or doc.get("name") or slug or "Bali Destination",
            "slug": slug,
            "category": _label(category, "Destination"),
            "location": ", ".join(
                part for part in [address.get("kabupaten"), address.get("provinsi")] if part
            )
            or "Bali",
            "image": _image_url(_cover_image(doc)),
            "href": f"/destinations/{category_slug}/{slug}" if slug else f"/destinations/{category_slug}",
            "price": None,
            "currency": "IDR",
            "rating": _property_rating(doc),
            "reviews": _property_review_count(doc),
        }

    if not docs:
        categories = await _load_categories(limit=limit)
        fallback_cards = [
            {
                "name": category["label"],
                "slug": None,
                "category": category["label"],
                "location": "Bali",
                "image": None,
                "href": f"/destinations/{str(category['id']).replace('_', '-')}",
                "price": None,
                "currency": "IDR",
                "rating": 0,
                "reviews": 0,
            }
            for category in categories[:limit]
        ]
        logger.warning(
            "[Home Progressive Destinations] primary query returned no docs; fallback_categories=%d",
            len(fallback_cards),
        )
        return fallback_cards

    # First pass: keep category diversity by choosing the strongest item per property type.
    best_by_category: dict[str, dict[str, Any]] = {}
    for doc in docs:
        category = str(doc.get("tipe_produk") or "").strip()
        if not category:
            continue

        current = best_by_category.get(category)
        if not current or doc_score(doc) > doc_score(current):
            best_by_category[category] = doc

    selected_docs = sorted(best_by_category.values(), key=doc_score, reverse=True)[:limit]
    selected_keys = {doc_key(doc) for doc in selected_docs}

    # Second pass: if there are fewer categories than slots, fill with the next best published properties.
    if len(selected_docs) < limit:
        for doc in sorted(docs, key=doc_score, reverse=True):
            key = doc_key(doc)
            if key in selected_keys:
                continue

            selected_docs.append(doc)
            selected_keys.add(key)

            if len(selected_docs) >= limit:
                break

    destinations = [to_destination_card(doc) for doc in selected_docs[:limit]]

    logger.info(
        "[Home Progressive Destinations] docs=%d selected=%s",
        len(docs),
        [
            {
                "name": item["name"],
                "category": item["category"],
                "rating": item.get("rating"),
                "reviews": item.get("reviews"),
            }
            for item in destinations
        ],
    )

    return destinations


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
        return await get_collection(collection_name).count_documents(query_filter)

    return await _with_timeout(query(), f"home.stats.{collection_name}", 0)


async def _load_stats() -> dict[str, int]:
    experiences, destinations, packages = await asyncio.gather(
        _count_documents("products", {"is_published": {"$ne": False}}),
        _count_documents("properties", {"is_published": {"$ne": False}}),
        _count_documents("packages", {"is_published": {"$ne": False}, "is_route_valid": True}),
    )

    return {
        "experiences": experiences,
        "destinations": destinations,
        "packages": packages,
    }


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def fast_home_page(request: Request):
    """Render the public homepage shell without waiting for MongoDB.

    Dynamic sections are loaded by /home/sections/{section_name}. This keeps
    the first HTML response fast and lets each DB-backed block fail gracefully.
    """

    context = {
        "request": request,
        "title": HOME_TITLE,
        "description": HOME_DESCRIPTION,
        "hero_image": None,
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
        context["stats"] = await _cached("stats", _load_stats)
    elif normalized_section == "categories":
        context["categories"] = await _cached("categories", _load_categories)
    elif normalized_section == "transport":
        context["experiences"] = await _cached("transport", _load_transport_tiers)
    elif normalized_section == "destinations":
        context["destinations"] = await _cached("destinations_v3", _load_destinations)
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
