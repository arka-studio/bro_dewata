"""Curated package admin editor and API overrides.

This patch keeps legacy package route APIs available, but makes package admin
creation/editing use a curated-experience data model instead of route builder.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

THEME_OPTIONS = {
    "spiritual": "Spiritual",
    "culture": "Culture",
    "nature": "Nature",
    "romantic": "Romantic",
    "adventure": "Adventure",
    "family": "Family",
    "wellness": "Wellness",
    "custom": "Custom",
}

PRICE_UNITS = {
    "per_person": "Per Person",
    "per_couple": "Per Couple",
    "per_group": "Per Group",
    "per_package": "Per Package",
}

WEEKDAYS = {
    "monday": "Monday",
    "tuesday": "Tuesday",
    "wednesday": "Wednesday",
    "thursday": "Thursday",
    "friday": "Friday",
    "saturday": "Saturday",
    "sunday": "Sunday",
}

DURATION_TYPE_OPTIONS = {
    "half-day": "Half Day",
    "full-day": "Full Day",
    "multi-day": "Multi-Day",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _json_safe(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    return value


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return slug or "package"


async def _unique_slug(name: str, requested_slug: str | None = None, current_slug: str | None = None) -> str:
    base = _slugify(requested_slug or name)
    candidate = base
    index = 2
    while True:
        query: dict[str, Any] = {"slug": candidate}
        if current_slug:
            query["slug"] = candidate
        existing = await get_collection("packages").find_one(query, {"slug": 1})
        if not existing or existing.get("slug") == current_slug:
            return candidate
        candidate = f"{base}-{index}"
        index += 1


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _clean_duration_type(value: Any) -> str:
    clean = _clean(value).lower().replace("_", "-")
    return clean if clean in DURATION_TYPE_OPTIONS else "full-day"


def _clean_list(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return [str(item).strip() for item in values if str(item or "").strip()]


def _clean_object_list(values: Any, allowed_keys: set[str]) -> list[dict[str, Any]]:
    if not isinstance(values, list):
        return []
    cleaned: list[dict[str, Any]] = []
    for item in values:
        if not isinstance(item, dict):
            continue
        row = {key: item.get(key) for key in allowed_keys if item.get(key) not in (None, "")}
        for key, value in list(row.items()):
            if isinstance(value, str):
                row[key] = value.strip()
        if any(str(value or "").strip() for value in row.values()):
            cleaned.append(row)
    return cleaned


def _number(value: Any, default: float | None = None) -> float | None:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int_or_none(value: Any) -> int | None:
    number = _number(value, None)
    return int(number) if number is not None else None


def _base_url() -> str:
    return str(getattr(settings, "BASE_URL", "") or "https://brodewata.com").rstrip("/")


def _package_url(package: dict[str, Any]) -> str:
    canonical = ((package.get("seo") or {}).get("canonical_url") or "").strip()
    if canonical:
        return canonical
    return f"{_base_url()}/packages/{package.get('slug')}"


def _absolute_url(url: str | None) -> str | None:
    value = str(url or "").strip()
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("/"):
        return f"{_base_url()}{value}"
    return f"{_base_url()}/{value}"


def _shorten(text: str, length: int = 155) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= length:
        return clean
    return clean[: length - 1].rsplit(" ", 1)[0].rstrip(".,;:-") + "…"


def _default_meta_title(package: dict[str, Any]) -> str:
    name = package.get("name") or "Bro Dewata Package"
    subtitle = package.get("subtitle")
    base = f"{name}: {subtitle}" if subtitle else name
    if "Bro Dewata" not in base:
        base = f"{base} | Bro Dewata"
    return _shorten(base, 65)


def _default_meta_description(package: dict[str, Any]) -> str:
    text = package.get("overview") or package.get("short_description") or package.get("description") or (package.get("subtitle") or "")
    return _shorten(text, 155)


def _generate_seo(package: dict[str, Any]) -> dict[str, Any]:
    seo = package.get("seo") or {}
    meta_title = seo.get("meta_title") or _default_meta_title(package)
    meta_description = seo.get("meta_description") or _default_meta_description(package)
    cover_url = package.get("cover_url") or seo.get("og_image") or ""
    return {
        "meta_title": meta_title,
        "meta_description": meta_description,
        "canonical_url": seo.get("canonical_url") or _package_url(package),
        "robots": seo.get("robots") or "index,follow",
        "og_title": seo.get("og_title") or package.get("name") or meta_title,
        "og_description": seo.get("og_description") or meta_description,
        "og_image": seo.get("og_image") or cover_url,
        "twitter_title": seo.get("twitter_title") or seo.get("og_title") or package.get("name") or meta_title,
        "twitter_description": seo.get("twitter_description") or seo.get("og_description") or meta_description,
        "twitter_image": seo.get("twitter_image") or seo.get("og_image") or cover_url,
        "keywords": _clean_list(seo.get("keywords") or []),
        "schema_enabled": seo.get("schema_enabled") is not False,
    }


def _generate_json_ld(package: dict[str, Any]) -> dict[str, Any]:
    seo = _generate_seo(package)
    url = seo["canonical_url"] or _package_url(package)
    image = _absolute_url(seo.get("og_image") or package.get("cover_url"))
    pricing = package.get("pricing") or {}
    amount = pricing.get("amount")
    currency = pricing.get("currency") or "USD"
    itinerary = package.get("itinerary") or []
    faqs = package.get("faqs") or (package.get("copywriting") or {}).get("faqs") or []
    tourist_types = package.get("target_audience") or []
    graph: list[dict[str, Any]] = [
        {
            "@type": "Organization",
            "@id": f"{_base_url()}/#organization",
            "name": "Bro Dewata",
            "url": _base_url(),
        },
        {
            "@type": "WebPage",
            "@id": f"{url}#webpage",
            "url": url,
            "name": seo["meta_title"],
            "description": seo["meta_description"],
            "about": {"@id": f"{url}#trip"},
        },
        {
            "@type": "TouristTrip",
            "@id": f"{url}#trip",
            "name": package.get("name"),
            "alternateName": package.get("subtitle"),
            "description": package.get("overview") or seo["meta_description"],
            "url": url,
            "provider": {"@id": f"{_base_url()}/#organization"},
            "touristType": tourist_types,
            "itinerary": {
                "@type": "ItemList",
                "numberOfItems": len(itinerary),
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": index + 1,
                        "item": {
                            "@type": "TouristAttraction",
                            "name": item.get("title") or f"Stop {index + 1}",
                            "description": item.get("description") or "",
                        },
                    }
                    for index, item in enumerate(itinerary)
                ],
            },
            "offers": {
                "@type": "Offer",
                "price": str(amount or ""),
                "priceCurrency": currency,
                "availability": "https://schema.org/InStock",
                "url": url,
            },
        },
        {
            "@type": "Product",
            "@id": f"{url}#product",
            "name": package.get("name"),
            "description": seo["meta_description"],
            "brand": {"@type": "Brand", "name": "Bro Dewata"},
            "offers": {
                "@type": "Offer",
                "price": str(amount or ""),
                "priceCurrency": currency,
                "availability": "https://schema.org/InStock",
                "url": url,
            },
        },
    ]
    if image:
        graph[2]["image"] = [image]
        graph[3]["image"] = [image]
    if faqs:
        graph.append({
            "@type": "FAQPage",
            "@id": f"{url}#faq",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": item.get("question") or "Question",
                    "acceptedAnswer": {"@type": "Answer", "text": item.get("answer") or ""},
                }
                for item in faqs
                if isinstance(item, dict) and (item.get("question") or item.get("answer"))
            ],
        })
    return {"@context": "https://schema.org", "@graph": graph}


def _validation_errors(package: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    seo = _generate_seo(package)
    pricing = package.get("pricing") or {}
    if not package.get("name"):
        errors.append("Name is required.")
    if not package.get("slug"):
        errors.append("Slug is required.")
    if not package.get("subtitle"):
        errors.append("Subtitle is recommended before publishing.")
    if not package.get("overview"):
        errors.append("Overview is required before publishing.")
    if not package.get("cover_url") and not seo.get("og_image"):
        errors.append("Cover image or OG image is required before publishing.")
    if not seo.get("meta_title"):
        errors.append("Meta title is required.")
    if not seo.get("meta_description"):
        errors.append("Meta description is required.")
    if _number(pricing.get("amount"), None) is None:
        errors.append("Price amount is required.")
    if not pricing.get("currency"):
        errors.append("Currency is required.")
    if not package.get("itinerary"):
        errors.append("At least one itinerary item is required.")
    if not package.get("inclusions"):
        errors.append("At least one inclusion is required.")
    if package.get("experience_theme") == "spiritual" and not package.get("important_notes"):
        errors.append("Important notes are required for spiritual packages.")
    return errors


def _default_curated_package_doc(payload: dict[str, Any], slug: str) -> dict[str, Any]:
    now = _now()
    price_amount = _number(payload.get("price_amount"), None)
    pricing = {
        "currency": _clean(payload.get("currency") or "USD"),
        "amount": price_amount,
        "unit": _clean(payload.get("price_unit") or "per_person"),
        "label": _clean(payload.get("price_label") or ""),
        "min_pax": _int_or_none(payload.get("min_pax")) or 1,
        "max_pax": _int_or_none(payload.get("max_pax")),
        "max_couples": _int_or_none(payload.get("max_couples")),
    }
    doc = {
        "name": _clean(payload.get("name")),
        "subtitle": _clean(payload.get("subtitle")),
        "slug": slug,
        "category_id": _clean(payload.get("category_id") or "tour-package"),
        "package_type": "curated_experience",
        "duration_type": _clean_duration_type(payload.get("duration_type")),
        "experience_theme": _clean(payload.get("experience_theme") or payload.get("theme") or "custom"),
        "target_audience": _clean_list(payload.get("target_audience") or []),
        "vendor_slug": _clean(payload.get("vendor_slug") or "bro-dewata"),
        "overview": _clean(payload.get("overview")),
        "description": _clean(payload.get("overview")),
        "short_description": _clean(payload.get("subtitle")),
        "cover_url": _clean(payload.get("cover_url")),
        "images": [],
        "story_sections": [],
        "itinerary": [],
        "pricing": pricing,
        "availability": {
            "available_days": _clean_list(payload.get("available_days") or []),
            "booking_mode": _clean(payload.get("booking_mode") or "request_only"),
        },
        "inclusions": [],
        "exclusions": [],
        "important_notes": [],
        "faqs": [],
        "seo": {},
        "copywriting": {"seo_title": "", "seo_description": "", "short_description": "", "long_description": "", "highlights": [], "itinerary": [], "faqs": []},
        "unit": None,
        "destinations": [],
        "route": {"provider": None, "profile": None, "status": "not_required", "route_score": None, "warning_messages": [], "blocked_reasons": []},
        "pricing_preview": {"currency": pricing["currency"], "unit_total": price_amount or 0, "note": "Curated package pricing is managed manually."},
        "overtime_policy": {"included_duration_hours": None, "overtime_per_hour": None, "note": "Curated package. Overtime policy is managed manually if needed."},
        "is_published": False,
        "is_popular": bool(payload.get("is_popular", False)),
        "is_route_valid": True,
        "created_at": now,
        "updated_at": now,
    }
    doc["seo"] = _generate_seo(doc)
    return doc


async def _get_package(slug: str) -> dict[str, Any]:
    package = await get_collection("packages").find_one({"slug": slug})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")
    item = _json_safe(package)
    item.setdefault("package_type", "curated_experience")
    item["duration_type"] = _clean_duration_type(item.get("duration_type"))
    item.setdefault("experience_theme", item.get("theme") or "custom")
    item.setdefault("subtitle", "")
    item.setdefault("overview", item.get("description") or "")
    item.setdefault("story_sections", [])
    item.setdefault("itinerary", [])
    item.setdefault("pricing", {})
    item.setdefault("availability", {})
    item.setdefault("inclusions", item.get("includes") or [])
    item.setdefault("exclusions", item.get("excludes") or [])
    item.setdefault("important_notes", item.get("conditions") or [])
    item.setdefault("faqs", (item.get("copywriting") or {}).get("faqs") or [])
    item["seo"] = _generate_seo(item)
    item["json_ld"] = _generate_json_ld(item)
    item["publish_errors"] = _validation_errors(item)
    return item


@router.get("/admin/packages/{slug}/edit", response_class=HTMLResponse)
async def curated_package_editor(slug: str, request: Request, admin: dict = Depends(require_admin)):
    package = await _get_package(slug)
    return templates.TemplateResponse(
        "admin/packages/curated_editor.html",
        {
            "request": request,
            "title": f"Edit Package - {package.get('name')}",
            "admin": admin,
            "package": package,
            "package_json": json.dumps(package, ensure_ascii=False, default=str),
            "theme_options": THEME_OPTIONS,
            "duration_type_options": DURATION_TYPE_OPTIONS,
            "price_units": PRICE_UNITS,
            "weekdays": WEEKDAYS,
        },
    )


@router.get("/admin/packages/{slug}/builder", response_class=HTMLResponse)
async def builder_redirect_to_curated_editor(slug: str, admin: dict = Depends(require_admin)):
    return RedirectResponse(url=f"/admin/packages/{slug}/edit", status_code=302)


@router.post("/api/admin/packages")
async def create_curated_package_api(request: Request, admin: dict = Depends(require_admin)):
    payload = await request.json()
    name = _clean(payload.get("name"))
    if not name:
        raise HTTPException(status_code=400, detail="Package name is required.")
    slug = await _unique_slug(name, payload.get("slug"))
    doc = _default_curated_package_doc(payload, slug)
    result = await get_collection("packages").insert_one(doc)
    doc["_id"] = result.inserted_id
    return _json_safe(doc)


@router.patch("/api/admin/packages/{slug}/curated")
async def update_curated_package_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    existing = await get_collection("packages").find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Package not found.")
    payload = await request.json()
    set_data: dict[str, Any] = {"updated_at": _now(), "package_type": "curated_experience", "is_route_valid": True}

    for field in ["name", "subtitle", "vendor_slug", "cover_url", "overview", "category_id"]:
        if field in payload:
            set_data[field] = _clean(payload.get(field))
    if "duration_type" in payload:
        set_data["duration_type"] = _clean_duration_type(payload.get("duration_type"))
    if "experience_theme" in payload or "theme" in payload:
        set_data["experience_theme"] = _clean(payload.get("experience_theme") or payload.get("theme") or "custom")
    if "slug" in payload and _clean(payload.get("slug")) and _clean(payload.get("slug")) != slug:
        set_data["slug"] = await _unique_slug(set_data.get("name") or existing.get("name") or slug, payload.get("slug"), current_slug=slug)
    if "target_audience" in payload:
        set_data["target_audience"] = _clean_list(payload.get("target_audience"))
    if "story_sections" in payload:
        set_data["story_sections"] = _clean_object_list(payload.get("story_sections"), {"title", "body"})
    if "itinerary" in payload:
        set_data["itinerary"] = _clean_object_list(payload.get("itinerary"), {"title", "description", "time", "location"})
    if "inclusions" in payload:
        set_data["inclusions"] = _clean_list(payload.get("inclusions"))
        set_data["includes"] = set_data["inclusions"]
    if "exclusions" in payload:
        set_data["exclusions"] = _clean_list(payload.get("exclusions"))
        set_data["excludes"] = set_data["exclusions"]
    if "important_notes" in payload:
        set_data["important_notes"] = _clean_list(payload.get("important_notes"))
        set_data["conditions"] = set_data["important_notes"]
    if "faqs" in payload:
        set_data["faqs"] = _clean_object_list(payload.get("faqs"), {"question", "answer"})
    if "pricing" in payload:
        pricing_payload = payload.get("pricing") or {}
        set_data["pricing"] = {
            "currency": _clean(pricing_payload.get("currency") or "USD"),
            "amount": _number(pricing_payload.get("amount"), None),
            "unit": _clean(pricing_payload.get("unit") or "per_person"),
            "label": _clean(pricing_payload.get("label")),
            "min_pax": _int_or_none(pricing_payload.get("min_pax")) or 1,
            "max_pax": _int_or_none(pricing_payload.get("max_pax")),
            "max_couples": _int_or_none(pricing_payload.get("max_couples")),
        }
    if "availability" in payload:
        availability_payload = payload.get("availability") or {}
        set_data["availability"] = {
            "available_days": _clean_list(availability_payload.get("available_days") or []),
            "booking_mode": _clean(availability_payload.get("booking_mode") or "request_only"),
            "notes": _clean(availability_payload.get("notes")),
        }
    if "seo" in payload:
        seo_payload = payload.get("seo") or {}
        set_data["seo"] = {
            "meta_title": _clean(seo_payload.get("meta_title")),
            "meta_description": _clean(seo_payload.get("meta_description")),
            "canonical_url": _clean(seo_payload.get("canonical_url")),
            "robots": _clean(seo_payload.get("robots") or "index,follow"),
            "og_title": _clean(seo_payload.get("og_title")),
            "og_description": _clean(seo_payload.get("og_description")),
            "og_image": _clean(seo_payload.get("og_image")),
            "twitter_title": _clean(seo_payload.get("twitter_title")),
            "twitter_description": _clean(seo_payload.get("twitter_description")),
            "twitter_image": _clean(seo_payload.get("twitter_image")),
            "keywords": _clean_list(seo_payload.get("keywords") or []),
            "schema_enabled": seo_payload.get("schema_enabled") is not False,
        }

    merged = {**_json_safe(existing), **_json_safe(set_data)}
    merged["seo"] = _generate_seo(merged)
    set_data["seo"] = merged["seo"]
    set_data["description"] = merged.get("overview") or merged.get("description") or ""
    set_data["short_description"] = merged.get("subtitle") or merged.get("short_description") or ""
    set_data["pricing_preview"] = {
        "currency": (merged.get("pricing") or {}).get("currency") or "USD",
        "unit_total": (merged.get("pricing") or {}).get("amount") or 0,
        "note": "Curated package pricing is managed manually.",
    }

    if "is_popular" in payload:
        set_data["is_popular"] = bool(payload.get("is_popular"))
    if "is_published" in payload:
        publish = bool(payload.get("is_published"))
        publish_errors = _validation_errors({**merged, **_json_safe(set_data)})
        if publish and publish_errors:
            raise HTTPException(status_code=400, detail=" ".join(publish_errors))
        set_data["is_published"] = publish

    await get_collection("packages").update_one({"slug": slug}, {"$set": set_data})
    updated_slug = set_data.get("slug") or slug
    return await get_curated_package_api(updated_slug, admin)


@router.get("/api/admin/packages/{slug}/curated")
async def get_curated_package_api(slug: str, admin: dict = Depends(require_admin)):
    return await _get_package(slug)


@router.get("/api/admin/packages/{slug}/seo-preview")
async def get_package_seo_preview(slug: str, admin: dict = Depends(require_admin)):
    package = await _get_package(slug)
    return {
        "seo": _generate_seo(package),
        "json_ld": _generate_json_ld(package),
        "publish_errors": _validation_errors(package),
    }


def _prepend_curated_routes() -> None:
    # Register local routes, then move them to the front so they override legacy routes.
    existing_count = len(admin_packages.router.routes)
    for route in router.routes:
        admin_packages.router.routes.append(route)
    new_routes = admin_packages.router.routes[existing_count:]
    old_routes = admin_packages.router.routes[:existing_count]
    admin_packages.router.routes = [*new_routes, *old_routes]


_prepend_curated_routes()
