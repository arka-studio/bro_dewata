from __future__ import annotations

import copy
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
EXPLORE_CACHE_TTL_SECONDS = 120
DEFAULT_BATCH_LIMIT = 8
MAX_BATCH_LIMIT = 16
_explore_cache: tuple[float, list[dict[str, Any]]] | None = None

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


async def _explore_experience_category_cards() -> list[dict[str, Any]]:
    """Return one best property card per category.

    Selection priority per category:
    1. highest rating
    2. highest review count
    3. latest updated/created document as tie breaker
    """
    try:
        docs = await get_collection("properties").find(
            {
                "is_published": {"$ne": False},
                "hidden": {"$ne": True},
                "tipe_produk": {"$nin": [None, ""]},
            },
            {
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
            },
        ).sort([
            ("rating", -1),
            ("source.rating", -1),
            ("user_ratings_total", -1),
            ("user_rating_count", -1),
            ("source.user_ratings_total", -1),
            ("source.user_rating_count", -1),
            ("updated_at", -1),
        ]).limit(10000).to_list(length=10000)
    except Exception:
        logger.exception("Explore experience categories query failed")
        return []

    best_by_category: dict[str, dict[str, Any]] = {}
    for doc in docs:
        category = str(doc.get("tipe_produk") or "").strip()
        if not category:
            continue

        category_slug = _category_slug(category)
        if category_slug in EXCLUDED_CATEGORY_SLUGS:
            continue

        rating = _property_rating(doc)
        reviews = _property_review_count(doc)
        if rating < MIN_RATING or reviews < MIN_REVIEW_COUNT:
            continue

        score = (rating, reviews, _timestamp_value(doc))
        current = best_by_category.get(category)
        if not current or score > current["_score"]:
            best_by_category[category] = {"doc": doc, "rating": rating, "reviews": reviews, "_score": score}

    selected = sorted(
        best_by_category.values(),
        key=lambda item: (item["rating"], item["reviews"], item["_score"][2]),
        reverse=True,
    )

    cards: list[dict[str, Any]] = []
    for item in selected:
        doc = item["doc"]
        category = str(doc.get("tipe_produk") or "destination").strip()
        category_name = _label(category, "Destination")
        category_slug = _category_slug(category)
        property_name = _property_name(doc)
        description = _short_description(doc)
        location = _property_location(doc)
        image = _image_url(_cover_image(doc))
        cards.append({
            "category_id": category,
            "category_name": category_name,
            "category_slug": category_slug,
            "href": f"/destinations/{category_slug}",
            "best_property_name": property_name,
            "rating": f"{item['rating']:.1f}",
            "review_count": item["reviews"],
            "location": location,
            "description": description,
            "image": image,
            "search_text": " ".join([category, category_name, property_name, description, location]).lower(),
        })

    logger.info(
        "[Explore Experience] selected category cards=%s",
        [
            {
                "category": card["category_name"],
                "top_pick": card["best_property_name"],
                "rating": card["rating"],
                "reviews": card["review_count"],
            }
            for card in cards
        ],
    )
    return cards


async def _cached_explore_experience_category_cards() -> list[dict[str, Any]]:
    global _explore_cache

    now = time.monotonic()
    if _explore_cache and now - _explore_cache[0] <= EXPLORE_CACHE_TTL_SECONDS:
        return copy.deepcopy(_explore_cache[1])

    cards = await _explore_experience_category_cards()
    _explore_cache = (now, copy.deepcopy(cards))
    return cards


def _slice_cards(cards: list[dict[str, Any]], offset: int, limit: int) -> dict[str, Any]:
    safe_offset = max(offset, 0)
    safe_limit = min(max(limit, 1), MAX_BATCH_LIMIT)
    total_count = len(cards)
    end = min(safe_offset + safe_limit, total_count)
    batch = cards[safe_offset:end]
    has_more = end < total_count

    return {
        "category_cards": batch,
        "total_count": total_count,
        "offset": safe_offset,
        "limit": safe_limit,
        "returned_count": len(batch),
        "has_more": has_more,
        "next_offset": end if has_more else None,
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
):
    cards = await _cached_explore_experience_category_cards()
    response = JSONResponse(_slice_cards(cards, offset, limit))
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
