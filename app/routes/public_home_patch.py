from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_products

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL
logger = logging.getLogger(__name__)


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


def _float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _timestamp(value: Any) -> float:
    if isinstance(value, datetime):
        return value.timestamp()
    try:
        return value.timestamp()
    except AttributeError:
        return 0.0


def _property_type(doc: dict) -> str:
    tipe = str(doc.get("tipe_produk") or "").strip()
    if not tipe or tipe.lower() in {"none", "null", "nan"}:
        return ""
    return tipe


def _property_rating(doc: dict) -> float:
    source = doc.get("source") or {}
    return _float(doc.get("rating", source.get("rating")), 0.0)


def _property_review_count(doc: dict) -> int:
    source = doc.get("source") or {}
    for value in [
        doc.get("user_ratings_total"),
        doc.get("user_rating_count"),
        source.get("user_ratings_total"),
        source.get("user_rating_count"),
    ]:
        reviews = _int(value, 0)
        if reviews > 0:
            return reviews
    return 0


def _property_cover_image(doc: dict) -> str | None:
    cover_url = str(doc.get("cover_url") or "").strip()
    if cover_url:
        return cover_url
    for image in doc.get("images") or []:
        url = str(image or "").strip()
        if url:
            return url
    return None


def _property_image_count(doc: dict) -> int:
    image_count = len([image for image in (doc.get("images") or []) if str(image or "").strip()])
    return image_count + (1 if str(doc.get("cover_url") or "").strip() else 0)


def _destination_sort_key(doc: dict) -> tuple:
    return (
        _property_rating(doc),
        _property_review_count(doc),
        _property_image_count(doc),
        _timestamp(doc.get("updated_at") or doc.get("created_at")),
    )


async def _popular_categories_from_properties(limit: int = 8) -> list[dict]:
    docs = await get_collection("properties").find(
        {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}},
        {"tipe_produk": 1, "rating": 1, "source.rating": 1},
    ).to_list(length=5000)

    grouped: dict[str, dict] = {}
    for doc in docs:
        tipe = _property_type(doc)
        if not tipe:
            continue
        row = grouped.setdefault(tipe, {"id": tipe, "count": 0, "max_rating": 0.0})
        row["count"] += 1
        row["max_rating"] = max(row["max_rating"], _property_rating(doc))

    selected = sorted(grouped.values(), key=lambda item: (-item["count"], -item["max_rating"], item["id"]))[:limit]
    categories = [
        {
            "id": item["id"],
            "label": _label(item["id"], "Destination"),
            "description": f"Explore curated {_label(item['id'], 'destination').lower()} places across Bali.",
        }
        for item in selected
    ]
    logger.info("[Home Popular Categories] selected=%d types=%s", len(categories), [item["id"] for item in categories])
    return categories


async def _popular_destinations_from_properties(limit: int = 6) -> list[dict]:
    docs = await get_collection("properties").find(
        {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}}
    ).to_list(length=5000)

    best_by_type: dict[str, dict] = {}
    candidate_count = 0
    for doc in docs:
        tipe = _property_type(doc)
        if not tipe:
            continue
        if not _property_cover_image(doc):
            continue
        if _property_rating(doc) < 4:
            continue
        if _property_review_count(doc) < 30:
            continue
        candidate_count += 1
        current = best_by_type.get(tipe)
        if current is None or _destination_sort_key(doc) > _destination_sort_key(current):
            best_by_type[tipe] = doc

    selected = sorted(best_by_type.values(), key=_destination_sort_key, reverse=True)[:limit]
    logger.info("[Home Popular Destinations] candidates=%d selected=%s", candidate_count, [
        {
            "name": doc.get("nama_tempat") or doc.get("name") or doc.get("slug"),
            "type": _property_type(doc),
            "rating": _property_rating(doc),
            "reviews": _property_review_count(doc),
        }
        for doc in selected
    ])
    return selected


def _tier_sort_key(tier: dict) -> tuple:
    if tier.get("sort_order") is not None:
        return (0, tier.get("sort_order"))
    order = ["standard", "standart", "premium", "luxury", "minibus"]
    tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("_id")).lower()
    return (1, order.index(tier_id) if tier_id in order else len(order), tier_id)


def _starting_tier_price(tier: dict) -> float | None:
    pricing = tier.get("pricing") or {}
    distance = pricing.get("distance") or {}
    hourly = pricing.get("hourly") or {}
    values = [
        distance.get("min_charge"),
        distance.get("base_price"),
        hourly.get("price_6h"),
        hourly.get("price_10h"),
        hourly.get("price_12h"),
    ]
    prices = [_float(value, 0.0) for value in values]
    prices = [price for price in prices if price > 0]
    return min(prices) if prices else None


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def patched_homepage(request: Request):
    products_col = get_collection("products")
    properties_col = get_collection("properties")
    packages_col = get_collection("packages")
    tiers_col = get_collection("master_tiers")

    active_tiers = await tiers_col.find({"is_active": {"$ne": False}}).to_list(length=100)
    active_tiers.sort(key=_tier_sort_key)

    experience_cards = []
    for tier in active_tiers:
        pricing = tier.get("pricing") or {}
        tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("_id")).lower()
        experience_cards.append({
            "name": tier.get("label") or tier_id.title(),
            "slug": tier_id,
            "category": tier.get("label") or tier_id.title(),
            "location": "Bali",
            "description": tier.get("description") or "Private transport unit for Bali trips.",
            "image": _image_url(tier.get("cover_url")),
            "currency": pricing.get("currency", "IDR"),
            "price": _starting_tier_price(tier),
            "href": f"/transportation?tier={tier_id}",
        })

    destination_cards = []
    for prop in await _popular_destinations_from_properties(limit=6):
        address = prop.get("alamat") or {}
        tipe = _property_type(prop)
        category_slug = tipe.replace("_", "-")
        slug = prop.get("slug") or ""
        name = prop.get("nama_tempat") or prop.get("name") or slug or "Untitled Destination"
        location = ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali"
        destination_cards.append({
            "name": name,
            "slug": slug,
            "category": _label(tipe, "Destination"),
            "location": location,
            "image": _image_url(_property_cover_image(prop)),
            "href": f"/destinations/{category_slug}/{slug}" if slug else f"/destinations/{category_slug}",
            "rating": _property_rating(prop),
            "reviews": _property_review_count(prop),
        })

    packages = await packages_col.find({"is_published": {"$ne": False}, "is_route_valid": True}).sort("updated_at", -1).to_list(length=4)
    package_cards = []
    for package in packages:
        preview = package.get("pricing_preview") or {}
        package_cards.append({
            "name": package.get("name") or "Curated Package",
            "slug": package.get("slug"),
            "category": _label(package.get("category_id"), "Package"),
            "location": _label(package.get("package_area"), "Bali"),
            "image": _image_url(package.get("cover_url")),
            "currency": preview.get("currency", "IDR"),
            "price": preview.get("estimated_total_for_2_adult") or preview.get("estimated_total_2_adults") or preview.get("unit_total"),
            "href": f"/products?category_id={package.get('category_id') or 'tour-package'}",
        })

    hero_image = next((card.get("image") for card in [*package_cards, *destination_cards, *experience_cards] if card.get("image")), None)

    return templates.TemplateResponse("public/home.html", {
        "request": request,
        "title": "Bro Dewata - Bali Experiences, Tours, Transport & Destinations",
        "description": "Discover Bali experiences, private transport, destinations, and curated travel packages with Bro Dewata.",
        "categories": await _popular_categories_from_properties(limit=8),
        "experiences": experience_cards,
        "destinations": destination_cards,
        "packages": package_cards,
        "hero_image": hero_image,
        "stats": {
            "experiences": await products_col.count_documents({"is_published": {"$ne": False}}),
            "destinations": await properties_col.count_documents({"is_published": {"$ne": False}}),
            "packages": await packages_col.count_documents({"is_published": {"$ne": False}, "is_route_valid": True}),
        },
    })
