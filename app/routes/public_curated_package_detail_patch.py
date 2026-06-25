"""Public curated package detail override.

The legacy package detail page was designed for route-builder packages and only
showed duration/stops/summary. This override renders the full curated package
content model: overview, story, itinerary, pricing, availability, inclusions,
exclusions, notes, FAQ, SEO metadata, JSON-LD, and package gallery images.
"""

from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.admin_curated_package_patch import _generate_json_ld, _generate_seo, _json_safe
from app.routes.public_package_routes import _image_url, _money, _whatsapp_number

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


def _package_whatsapp_url(package: dict) -> str:
    name = package.get("name") or "a Bali package"
    message = f"Hi Bro Dewata! I want to ask about the package: {name}."
    return f"https://wa.me/{_whatsapp_number()}?text={quote(message)}"


def _pricing_summary(package: dict) -> dict:
    pricing = package.get("pricing") or {}
    preview = package.get("pricing_preview") or {}
    currency = pricing.get("currency") or preview.get("currency") or "IDR"
    amount = pricing.get("amount") or preview.get("unit_total")
    unit = pricing.get("unit") or "per_package"
    label = pricing.get("label") or _money(amount, currency)
    return {
        "currency": currency,
        "amount": amount,
        "unit": unit,
        "label": label,
        "unit_label": str(unit).replace("_", " "),
        "min_pax": pricing.get("min_pax"),
        "max_pax": pricing.get("max_pax"),
        "max_couples": pricing.get("max_couples"),
    }


def _gallery_images(package: dict) -> list[str]:
    values: list[str] = []
    cover = package.get("cover_url")
    if cover:
        values.append(str(cover))
    for image in package.get("images") or []:
        if image:
            values.append(str(image))

    normalized: list[str] = []
    for image in values:
        src = _image_url(image)
        if src and src not in normalized:
            normalized.append(src)
        if len(normalized) >= 5:
            break

    if not normalized:
        normalized.append(_image_url(None))
    return normalized[:5]


def _normalize_package(package: dict) -> dict:
    item = _json_safe(package)
    item.setdefault("subtitle", "")
    item.setdefault("overview", item.get("description") or "")
    item.setdefault("story_sections", [])
    item.setdefault("itinerary", [])
    item.setdefault("availability", {})
    item.setdefault("inclusions", item.get("includes") or [])
    item.setdefault("exclusions", item.get("excludes") or [])
    item.setdefault("important_notes", item.get("conditions") or [])
    item.setdefault("faqs", (item.get("copywriting") or {}).get("faqs") or [])
    item["images"] = _gallery_images(item)
    item["cover_url"] = item["images"][0] if item["images"] else _image_url(item.get("cover_url"))
    item["pricing_summary"] = _pricing_summary(item)
    item["seo"] = _generate_seo(item)
    item["json_ld"] = _generate_json_ld(item)
    item["whatsapp_url"] = _package_whatsapp_url(item)
    return item


@router.get("/packages/{slug}", response_class=HTMLResponse, tags=["Public Packages"])
async def curated_package_detail_page(request: Request, slug: str):
    package = await get_collection("packages").find_one({"slug": slug, "is_published": True})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")

    item = _normalize_package(package)
    return templates.TemplateResponse(
        "public/curated_package_detail.html",
        {
            "request": request,
            "title": item["seo"].get("meta_title") or f"{item.get('name')} | Bro Dewata Packages",
            "description": item["seo"].get("meta_description") or item.get("overview") or "Bro Dewata curated package.",
            "package": item,
            "json_ld": json.dumps(item.get("json_ld") or {}, ensure_ascii=False, default=str),
            "whatsapp_number": _whatsapp_number(),
        },
    )


def _prepend_public_curated_detail_route() -> None:
    existing_count = len(admin_packages.router.routes)
    for route in router.routes:
        admin_packages.router.routes.append(route)
    new_routes = admin_packages.router.routes[existing_count:]
    old_routes = admin_packages.router.routes[:existing_count]
    admin_packages.router.routes = [*new_routes, *old_routes]


_prepend_public_curated_detail_route()
