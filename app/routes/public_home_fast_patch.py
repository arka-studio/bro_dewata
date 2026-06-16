from __future__ import annotations

import logging
from typing import Any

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
    for value in [distance.get("min_charge"), distance.get("base_price"), hourly.get("price_6h"), hourly.get("price_10h"), hourly.get("price_12h")]:
        try:
            if value and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    return None


async def _safe_count(collection_name: str, query: dict) -> int:
    try:
        return await get_collection(collection_name).count_documents(query)
    except Exception:
        logger.exception("Home fast patch count failed: %s", collection_name)
        return 0


async def _popular_destinations_by_rating_and_reviews(limit: int = 6) -> list[dict]:
    """Return one destination per category with rating >= 4.0.

    Selection priority per category:
    1. highest review count
    2. highest rating
    3. latest updated/created document as tie breaker
    """
    try:
        docs = await get_collection("properties").find(
            {
                "is_published": {"$ne": False},
                "slug": {"$nin": [None, ""]},
                "tipe_produk": {"$nin": [None, ""]},
            },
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
        ).sort([
            ("user_ratings_total", -1),
            ("user_rating_count", -1),
            ("source.user_ratings_total", -1),
            ("source.user_rating_count", -1),
            ("rating", -1),
            ("source.rating", -1),
        ]).limit(800).to_list(length=800)
    except Exception:
        logger.exception("Home fast patch popular destinations query failed")
        return []

    best_by_category: dict[str, dict] = {}
    for doc in docs:
        category = str(doc.get("tipe_produk") or "").strip()
        if not category:
            continue
        rating = _property_rating(doc)
        reviews = _property_review_count(doc)
        if rating < 4.0:
            continue

        timestamp = doc.get("updated_at") or doc.get("created_at")
        try:
            timestamp_value = timestamp.timestamp()
        except AttributeError:
            timestamp_value = 0

        candidate_score = (reviews, rating, timestamp_value)
        current = best_by_category.get(category)
        if not current or candidate_score > current["_score"]:
            best_by_category[category] = {
                "doc": doc,
                "rating": rating,
                "reviews": reviews,
                "_score": candidate_score,
            }

    selected = sorted(
        best_by_category.values(),
        key=lambda item: (item["reviews"], item["rating"], item["_score"][2]),
        reverse=True,
    )[:limit]

    destinations: list[dict] = []
    for item in selected:
        doc = item["doc"]
        category = str(doc.get("tipe_produk") or "destination")
        category_slug = category.replace("_", "-")
        slug = doc.get("slug")
        address = doc.get("alamat") or {}
        destinations.append({
            "name": doc.get("nama_tempat") or doc.get("name") or slug or "Bali Destination",
            "slug": slug,
            "category": _label(category, "Destination"),
            "location": ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali",
            "image": _image_url(_cover_image(doc)),
            "href": f"/destinations/{category_slug}/{slug}" if slug else f"/destinations/{category_slug}",
            "price": None,
            "currency": "IDR",
            "rating": item["rating"],
            "reviews": item["reviews"],
        })

    logger.info(
        "[Home Fast Patch Popular Destinations] selected=%s",
        [{"name": item["name"], "category": item["category"], "rating": item.get("rating"), "reviews": item.get("reviews")} for item in destinations],
    )
    return destinations


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def fast_home_page(request: Request):
    """Fast fallback homepage.

    This route is registered through admin_packages.router, which is included before
    app.main's original / route. It avoids the heavier homepage queries so the
    public index remains available even if a large properties collection slows down.
    """
    categories: list[dict] = []
    experiences: list[dict] = []
    destinations: list[dict] = []
    packages: list[dict] = []

    try:
        category_docs = await get_collection("properties").find(
            {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}},
            {"tipe_produk": 1},
        ).sort("updated_at", -1).limit(80).to_list(length=80)
        seen = set()
        for doc in category_docs:
            category = str(doc.get("tipe_produk") or "").strip()
            if not category or category in seen:
                continue
            seen.add(category)
            categories.append({
                "id": category,
                "label": _label(category),
                "description": f"Explore {_label(category)} experiences in Bali.",
            })
            if len(categories) >= 8:
                break
    except Exception:
        logger.exception("Home fast patch categories failed")

    try:
        tiers = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).sort("sort_order", 1).limit(6).to_list(length=6)
        for tier in tiers:
            tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("_id") or "standard").lower()
            pricing = tier.get("pricing") or {}
            experiences.append({
                "name": tier.get("label") or tier_id.title(),
                "slug": tier_id,
                "category": tier.get("label") or "Transport",
                "location": "Bali",
                "description": tier.get("description") or "Private transport unit for Bali trips.",
                "image": _image_url(tier.get("cover_url")),
                "currency": pricing.get("currency") or "IDR",
                "price": _price_from_tier(tier),
                "href": f"/transportation?tier={tier_id}",
            })
    except Exception:
        logger.exception("Home fast patch transport tiers failed")

    try:
        destinations = await _popular_destinations_by_rating_and_reviews(limit=6)
    except Exception:
        logger.exception("Home fast patch destinations failed")

    try:
        package_docs = await get_collection("packages").find(
            {"is_published": {"$ne": False}, "is_route_valid": True},
            {"name": 1, "slug": 1, "category_id": 1, "package_area": 1, "cover_url": 1, "pricing_preview": 1},
        ).sort("updated_at", -1).limit(4).to_list(length=4)
        for package in package_docs:
            preview = package.get("pricing_preview") or {}
            packages.append({
                "name": package.get("name") or "Curated Package",
                "slug": package.get("slug"),
                "category": _label(package.get("category_id"), "Package"),
                "location": _label(package.get("package_area"), "Bali"),
                "image": _image_url(package.get("cover_url")),
                "currency": preview.get("currency", "IDR"),
                "price": preview.get("estimated_total_for_2_adult") or preview.get("estimated_total_2_adults") or preview.get("unit_total"),
                "href": f"/products?category_id={package.get('category_id') or 'tour-package'}",
            })
    except Exception:
        logger.exception("Home fast patch packages failed")

    hero_image = next((card.get("image") for card in [*packages, *destinations, *experiences] if card.get("image")), None)
    context = {
        "request": request,
        "title": "Bro Dewata - Bali Experiences, Tours, Transport & Destinations",
        "description": "Discover Bali experiences, private transport, destinations, and curated travel packages with Bro Dewata.",
        "categories": categories,
        "experiences": experiences,
        "destinations": destinations,
        "packages": packages,
        "hero_image": hero_image,
        "stats": {
            "experiences": await _safe_count("products", {"is_published": {"$ne": False}}),
            "destinations": await _safe_count("properties", {"is_published": {"$ne": False}}),
            "packages": await _safe_count("packages", {"is_published": {"$ne": False}, "is_route_valid": True}),
        },
    }
    return templates.TemplateResponse("public/home.html", context)
