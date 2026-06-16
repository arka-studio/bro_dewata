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
        destination_docs = await get_collection("properties").find(
            {"is_published": {"$ne": False}, "slug": {"$nin": [None, ""]}},
            {"slug": 1, "nama_tempat": 1, "name": 1, "tipe_produk": 1, "alamat": 1, "cover_url": 1, "images": 1},
        ).sort("updated_at", -1).limit(6).to_list(length=6)
        for doc in destination_docs:
            category = str(doc.get("tipe_produk") or "destination")
            category_slug = category.replace("_", "-")
            slug = doc.get("slug")
            address = doc.get("alamat") or {}
            image = doc.get("cover_url") or ((doc.get("images") or [None])[0] if isinstance(doc.get("images"), list) else None)
            destinations.append({
                "name": doc.get("nama_tempat") or doc.get("name") or slug or "Bali Destination",
                "slug": slug,
                "category": _label(category, "Destination"),
                "location": ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali",
                "image": _image_url(image),
                "href": f"/destinations/{category_slug}/{slug}" if slug else f"/destinations/{category_slug}",
                "price": None,
                "currency": "IDR",
            })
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
