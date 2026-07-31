from __future__ import annotations

import logging
from typing import Any

from fastapi import Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import public_destinations
from app.routes.product_factory import _humanize_label, _image_url

logger = logging.getLogger(__name__)
router = public_destinations.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

PAGE_SIZE = 9
MAX_PAGE_SIZE = 18
DESTINATION_MIN_RATING = 4.0
DESTINATION_MIN_REVIEWS = 30

HERO_CONTENT = {
    "temple": {"title": "Temple Destinations in Bali", "subtitle": "Discover peaceful temples, sacred sites, and cultural landmarks across Bali."},
    "water-sport": {"title": "Water Sport Experiences in Bali", "subtitle": "Explore exciting water activities and ocean adventures around Bali."},
    "hiking-trail": {"title": "Hiking Trails in Bali", "subtitle": "Find scenic routes, nature walks, and outdoor adventures across Bali."},
    "tourist-attraction": {"title": "Tourist Attractions in Bali", "subtitle": "Explore curated places and must-visit attractions across Bali."},
    "point-of-interest": {"title": "Points of Interest in Bali", "subtitle": "Discover unique landmarks, hidden gems, and notable places around Bali."},
    "default": {"title": "Explore Bali Destinations", "subtitle": "Discover curated destinations and experiences across Bali."},
}


def _category_query(category_slug: str) -> tuple[dict[str, Any], str, str]:
    if category_slug == "all":
        return {"is_published": {"$ne": False}, "hidden": {"$ne": True}}, "all", "All"

    tipe_produk = category_slug.replace("-", "_")
    return {
        "tipe_produk": tipe_produk,
        "is_published": {"$ne": False},
        "hidden": {"$ne": True},
    }, tipe_produk, _humanize_label(tipe_produk)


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


def _property_rating(prop: dict[str, Any]) -> float:
    rating = _to_float(prop.get("rating"), 0.0)
    if rating > 0:
        return rating

    source = prop.get("source") or {}
    return _to_float(source.get("rating"), 0.0)


def _property_review_count(prop: dict[str, Any]) -> int:
    for key in ["user_ratings_total", "user_rating_count", "reviews", "review_count"]:
        count = _to_int(prop.get(key), 0)
        if count > 0:
            return count

    source = prop.get("source") or {}
    for key in ["user_ratings_total", "user_rating_count", "reviews", "review_count"]:
        count = _to_int(source.get(key), 0)
        if count > 0:
            return count

    return 0


def _first_valid_image(prop: dict[str, Any]) -> str | None:
    images = prop.get("images")
    if not isinstance(images, list):
        return None

    for item in images:
        if isinstance(item, str) and item.strip():
            return item.strip()

        if isinstance(item, dict):
            for key in ["url", "src", "image_url", "path"]:
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()

    return None


def _description_from_property(prop: dict[str, Any]) -> str:
    description = (prop.get("meta_data") or {}).get("description")
    if description:
        return str(description)

    html_content = prop.get("konten_halaman_website") or prop.get("description") or prop.get("short_description") or ""
    text_content = str(html_content)
    for tag in ["<p>", "</p>", "<b>", "</b>", "<br>", "<br/>", "<br />"]:
        text_content = text_content.replace(tag, " ")
    text_content = " ".join(text_content.split()).strip()
    return text_content[:150] + "..." if len(text_content) > 150 else text_content


def _rating_from_property(prop: dict[str, Any]) -> str | None:
    """Return rating from property data, falling back to Google source rating."""
    rating = _property_rating(prop)
    if rating <= 0:
        return None
    return f"{rating:.1f}"


def _mongo_number_expr(field_path: str) -> dict[str, Any]:
    return {
        "$convert": {
            "input": field_path,
            "to": "double",
            "onError": 0,
            "onNull": 0,
        }
    }


def _quality_pipeline(
    query: dict[str, Any],
    projection: dict[str, int],
    safe_offset: int,
    safe_limit: int,
) -> list[dict[str, Any]]:
    direct_rating = _mongo_number_expr("$rating")
    source_rating = _mongo_number_expr("$source.rating")

    review_candidates = [
        _mongo_number_expr("$user_ratings_total"),
        _mongo_number_expr("$user_rating_count"),
        _mongo_number_expr("$reviews"),
        _mongo_number_expr("$review_count"),
        _mongo_number_expr("$source.user_ratings_total"),
        _mongo_number_expr("$source.user_rating_count"),
        _mongo_number_expr("$source.reviews"),
        _mongo_number_expr("$source.review_count"),
    ]

    return [
        {
            "$match": {
                **query,
                "images.0": {"$exists": True, "$nin": [None, ""]},
            }
        },
        {
            "$addFields": {
                "_resolved_rating": {
                    "$cond": [
                        {"$gt": [direct_rating, 0]},
                        direct_rating,
                        source_rating,
                    ]
                },
                "_resolved_reviews": {"$max": review_candidates},
            }
        },
        {
            "$match": {
                "_resolved_rating": {"$gte": DESTINATION_MIN_RATING},
                "_resolved_reviews": {"$gte": DESTINATION_MIN_REVIEWS},
            }
        },
        {
            "$sort": {
                "_resolved_rating": -1,
                "_resolved_reviews": -1,
                "updated_at": -1,
                "created_at": -1,
                "nama_tempat": 1,
            }
        },
        {"$skip": safe_offset},
        {"$limit": safe_limit + 1},
        {"$project": projection},
    ]


def _card_from_property(prop: dict[str, Any], fallback_type: str) -> dict[str, Any]:
    address = prop.get("alamat") or {}
    image = _first_valid_image(prop)
    location = ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali"
    prop_slug = prop.get("slug") or ""
    prop_tipe = prop.get("tipe_produk") or fallback_type
    prop_cat_slug = str(prop_tipe).replace("_", "-")
    card_href = f"/destinations/{prop_cat_slug}/{prop_slug}" if prop_slug else f"/destinations/{prop_cat_slug}"
    description = _description_from_property(prop)

    return {
        "name": prop.get("nama_tempat") or prop.get("name") or prop_slug or "Untitled Destination",
        "slug": prop_slug,
        "category": _humanize_label(prop.get("tipe_produk")),
        "location": location,
        "description": description,
        "image": _image_url(image),
        "href": card_href,
        "rating": _rating_from_property(prop),
        "reviews": _property_review_count(prop),
        "search_text": " ".join([
            str(prop.get("nama_tempat") or prop.get("name") or prop_slug or ""),
            str(prop.get("tipe_produk") or ""),
            location,
            description,
        ]).lower(),
    }


@router.get("/{category_slug}", response_class=HTMLResponse)
async def progressive_category_landing(request: Request, category_slug: str):
    _, _tipe_produk, category_label = _category_query(category_slug)

    if category_slug == "all":
        hero = {"title": "All Destinations in Bali", "subtitle": "Browse all curated destinations and places across Bali."}
    else:
        hero = HERO_CONTENT.get(category_slug, HERO_CONTENT["default"])

    context = {
        "request": request,
        "title": f"{hero['title']} | Bro Dewata",
        "description": f"Discover {category_label.lower()} destinations in Bali with Bro Dewata. {hero['subtitle']}",
        "hero_title": hero["title"],
        "hero_subtitle": hero["subtitle"],
        "category_slug": category_slug,
        "category_label": category_label,
        "progressive_destinations": True,
    }
    return templates.TemplateResponse("public/category_progressive.html", context)


@router.get("/{category_slug}/data", response_class=JSONResponse)
async def progressive_category_data(
    category_slug: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
):
    query, tipe_produk, category_label = _category_query(category_slug)
    safe_offset = max(offset, 0)
    safe_limit = min(max(limit, 1), MAX_PAGE_SIZE)

    projection = {
        "slug": 1,
        "nama_tempat": 1,
        "name": 1,
        "tipe_produk": 1,
        "alamat": 1,
        "images": 1,
        "cover_url": 1,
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
        "meta_data.description": 1,
        "konten_halaman_website": 1,
        "description": 1,
        "short_description": 1,
    }

    try:
        pipeline = _quality_pipeline(query, projection, safe_offset, safe_limit)
        cursor = get_collection("properties").aggregate(pipeline, maxTimeMS=2500)
        raw_docs = await cursor.to_list(length=safe_limit + 1)
        docs = raw_docs[:safe_limit]
    except Exception:
        logger.exception("Destination category batch query failed category=%s offset=%s", category_slug, safe_offset)
        raw_docs = []
        docs = []

    cards = [_card_from_property(prop, tipe_produk) for prop in docs]
    next_offset = safe_offset + len(docs)
    has_more = len(raw_docs) > safe_limit

    logger.info(
        "[Destination Category] batch category=%s offset=%s returned=%s has_more=%s min_rating=%.1f min_reviews=%s",
        category_slug,
        safe_offset,
        len(cards),
        has_more,
        DESTINATION_MIN_RATING,
        DESTINATION_MIN_REVIEWS,
    )

    response = JSONResponse({
        "destinations": cards,
        "category_label": category_label,
        "offset": safe_offset,
        "limit": safe_limit,
        "returned_count": len(cards),
        "loaded_count": next_offset,
        "has_more": has_more,
        "next_offset": next_offset if has_more else None,
    })
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


# Move these two progressive routes before the legacy category/detail routes.
if len(router.routes) >= 2:
    data_route = router.routes.pop()
    category_route = router.routes.pop()
    router.routes.insert(0, category_route)
    router.routes.insert(1, data_route)

    # Ensure literal area routes win over the generic category wildcard routes.
    area_route_index = next(
        (idx for idx, route in enumerate(router.routes) if getattr(route, "path", "") == "/areas/{area_slug}"),
        None,
    )
    if area_route_index is not None:
        area_route = router.routes.pop(area_route_index)
        generic_index = next(
            (idx for idx, route in enumerate(router.routes) if getattr(route, "path", "").startswith("/{category_slug}")),
            0,
        )
        router.routes.insert(generic_index, area_route)
