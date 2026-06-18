from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages, public_home_fast_patch

logger = logging.getLogger(__name__)
router = admin_packages.router

MIN_RATING = 4.0
MIN_REVIEW_COUNT = 50
DEFAULT_BATCH_LIMIT = 8
MAX_BATCH_LIMIT = 16
BATCH_SCAN_WINDOW = 240
CATEGORY_CACHE_TTL_SECONDS = 300

_category_cards_cache: dict[str, Any] = {
    "expires_at": 0.0,
    "cards": [],
    "scanned_count": 0,
}

EXCLUDED_CATEGORY_SLUGS = {
    "association-or-organization",
    "bed-and-breakfast",
    "cemetery",
    "chocolate-factory",
    "clothing-store",
    "cosmetics-store",
    "dog-park",
    "educational-institution",
    "event-venue",
    "farmstay",
    "ferry-service",
    "gift-shop",
    "guest-house",
    "health",
    "library",
    "lodging",
    "lounge-bar",
    "massage-spa",
    "sports-center",
    "observation-deck",
    "parking-lot",
    "pet-care",
    "pet-store",
    "public-bath",
    "service",
    "shopping-mall",
    "spa",
    "sports-complex",
    "sports-school",
    "store",
    "swimming-pool",
    "tour-agency",
    "tourist-information-center",
    "transportation-service",
    "travel-agency",
    "visitor-center",
    "wellness-center",
}

templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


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


def _category_slug(value: str | None) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("_", "-").replace("/", "-").replace(" ", "-")
    while "--" in text:
        text = text.replace("--", "-")
    return text.strip("-") or "destination"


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


def _property_name(doc: dict[str, Any]) -> str:
    return doc.get("nama_tempat") or doc.get("name") or doc.get("title") or doc.get("slug") or "Bali Destination"


def _property_location(doc: dict[str, Any]) -> str:
    address = doc.get("alamat") or {}
    return ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali"


def _timestamp_value(doc: dict[str, Any]) -> float:
    timestamp = doc.get("updated_at") or doc.get("created_at")
    try:
        return timestamp.timestamp()
    except AttributeError:
        return 0.0


def _short_description(doc: dict[str, Any]) -> str:
    description = (
        doc.get("short_description")
        or doc.get("description")
        or (doc.get("meta_data") or {}).get("description")
        or doc.get("konten_halaman_website")
        or ""
    )
    for tag in ["<p>", "</p>", "<b>", "</b>", "<br>", "<br/>", "<br />"]:
        description = str(description).replace(tag, " ")
    return " ".join(str(description).split())[:180]


def _explore_projection() -> dict[str, int]:
    return {
        "slug": 1,
        "nama_tempat": 1,
        "name": 1,
        "title": 1,
        "tipe_produk": 1,
        "alamat": 1,
        "cover_url": 1,
        "images": 1,
        "short_description": 1,
        "description": 1,
        "meta_data.description": 1,
        "konten_halaman_website": 1,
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
    }


def _base_explore_query() -> dict[str, Any]:
    return {
        "is_published": {"$ne": False},
        "hidden": {"$ne": True},
        "tipe_produk": {"$nin": [None, ""]},
        "$or": [
            {"cover_url": {"$nin": [None, ""]}},
            {"images.0": {"$exists": True}},
        ],
    }


def _card_from_doc(doc: dict[str, Any], rating: float, reviews: int) -> dict[str, Any]:
    category = str(doc.get("tipe_produk") or "destination").strip()
    category_name = _label(category, "Destination")
    category_slug = _category_slug(category)
    property_name = _property_name(doc)
    description = _short_description(doc)
    location = _property_location(doc)
    image = _image_url(_cover_image(doc))
    return {
        "category_id": category,
        "category_name": category_name,
        "category_slug": category_slug,
        "href": f"/destinations/{category_slug}",
        "best_property_name": property_name,
        "rating": f"{rating:.1f}",
        "review_count": reviews,
        "location": location,
        "description": description,
        "image": image,
        "search_text": " ".join([category, category_name, property_name, description, location]).lower(),
    }


def _parse_seen_slugs(value: str | None) -> set[str]:
    if not value:
        return set()
    return {item.strip() for item in value.split(",") if item.strip()}


def _cache_is_fresh() -> bool:
    return float(_category_cards_cache.get("expires_at") or 0.0) > time.time()


async def _explore_experience_all_category_cards() -> tuple[list[dict[str, Any]], int, bool]:
    """Build and cache category cards before slicing.

    The page displays unique categories, not raw property documents. Therefore
    pagination must happen after filtering, grouping, and sorting categories.
    """
    if _cache_is_fresh():
        return (
            list(_category_cards_cache.get("cards") or []),
            int(_category_cards_cache.get("scanned_count") or 0),
            True,
        )

    collection = get_collection("properties")
    best_by_category: dict[str, dict[str, Any]] = {}
    scanned_count = 0

    try:
        cursor = collection.find(_base_explore_query(), _explore_projection()).batch_size(BATCH_SCAN_WINDOW)
        try:
            cursor = cursor.max_time_ms(7500)
        except AttributeError:
            pass

        async for doc in cursor:
            scanned_count += 1
            category = str(doc.get("tipe_produk") or "").strip()
            category_slug = _category_slug(category)
            if not category or category_slug in EXCLUDED_CATEGORY_SLUGS:
                continue

            rating = _property_rating(doc)
            reviews = _property_review_count(doc)
            if rating < MIN_RATING or reviews < MIN_REVIEW_COUNT:
                continue

            score = (rating, reviews, _timestamp_value(doc))
            current = best_by_category.get(category_slug)
            if not current or score > current["score"]:
                best_by_category[category_slug] = {
                    "doc": doc,
                    "rating": rating,
                    "reviews": reviews,
                    "score": score,
                }

    except Exception:
        logger.exception("Explore experience category cache build failed")
        cached_cards = list(_category_cards_cache.get("cards") or [])
        cached_scanned = int(_category_cards_cache.get("scanned_count") or 0)
        if cached_cards:
            return cached_cards, cached_scanned, True
        return [], scanned_count, False

    selected = sorted(
        best_by_category.values(),
        key=lambda item: (item["rating"], item["reviews"], item["score"][2]),
        reverse=True,
    )
    cards = [_card_from_doc(item["doc"], item["rating"], item["reviews"]) for item in selected]

    _category_cards_cache.update(
        {
            "expires_at": time.time() + CATEGORY_CACHE_TTL_SECONDS,
            "cards": cards,
            "scanned_count": scanned_count,
        }
    )

    return cards, scanned_count, False


async def _explore_experience_category_cards_batch(
    *,
    offset: int,
    limit: int,
    seen_slugs: set[str],
) -> dict[str, Any]:
    safe_offset = max(offset, 0)
    safe_limit = min(max(limit, 1), MAX_BATCH_LIMIT)

    all_cards, scanned_count, cache_hit = await _explore_experience_all_category_cards()

    next_offset = safe_offset + safe_limit
    cards = all_cards[safe_offset:next_offset]
    total_count = len(all_cards)
    has_more = next_offset < total_count

    logger.info(
        "[Explore Experience] category batch offset=%s next_offset=%s total=%s scanned=%s returned=%s has_more=%s cache_hit=%s",
        safe_offset,
        next_offset if has_more else None,
        total_count,
        scanned_count,
        len(cards),
        has_more,
        cache_hit,
    )

    return {
        "category_cards": cards,
        "total_count": total_count,
        "loaded_count": min(total_count, len(seen_slugs) + len(cards)),
        "offset": safe_offset,
        "limit": safe_limit,
        "returned_count": len(cards),
        "scanned_count": scanned_count,
        "has_more": has_more,
        "next_offset": next_offset if has_more else None,
        "cache_hit": cache_hit,
    }


@router.get("/explore-experience", response_class=HTMLResponse, tags=["Pages"])
async def explore_experience(request: Request):
    context = {
        "request": request,
        "title": "Explore Experiences - Bro Dewata",
        "description": "Browse Bro Dewata destination categories powered by published properties with rating 4+ and minimum 50 reviews.",
        "initial_query": (request.query_params.get("q") or "").strip(),
        "progressive_explore": True,
    }
    return templates.TemplateResponse("public/explore_experience.html", context)


@router.get("/explore-experience/data", response_class=JSONResponse, tags=["Pages"])
async def explore_experience_data(
    offset: int = Query(0, ge=0),
    limit: int = Query(DEFAULT_BATCH_LIMIT, ge=1, le=MAX_BATCH_LIMIT),
    seen: str = Query(""),
):
    payload = await _explore_experience_category_cards_batch(
        offset=offset,
        limit=limit,
        seen_slugs=_parse_seen_slugs(seen),
    )
    response = JSONResponse(payload)
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def home_explore_button_patch(request: Request):
    response = await public_home_fast_patch.fast_home_page(request)
    body = getattr(response, "body", b"")
    if not body:
        return response

    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    html = html.replace(
        'href="/products/?category_id=all" class="btn btn-primary">Explore Experiences',
        'href="/explore-experience" class="btn btn-primary">Explore Experiences',
    )
    html = html.replace(
        'href="/products/?category_id=all" class="btn btn-secondary">Browse All',
        'href="/explore-experience" class="btn btn-secondary">Browse All',
    )
    return HTMLResponse(content=html, status_code=response.status_code)


# The homepage patch must run before the original / route registered by public_home_fast_patch.
if router.routes:
    router.routes.insert(0, router.routes.pop())
