"""Curated package image gallery save and upload overrides.

Adds support for up to 5 package images, an explicit selected cover image,
and Cloudflare R2 WebP uploads for curated package gallery assets.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.admin_curated_package_patch import (
    _clean_duration_type,
    _clean,
    _clean_list,
    _clean_object_list,
    _generate_seo,
    _int_or_none,
    _json_safe,
    _now,
    _number,
    _unique_slug,
    _validation_errors,
    get_curated_package_api,
)
from app.services.package_image_service import upload_package_image
from app.services.r2_storage_service import R2StorageError

router = APIRouter()


def _clean_image_list(values: Any, cover_url: str | None = None) -> list[str]:
    images: list[str] = []
    for value in values if isinstance(values, list) else []:
        url = _clean(value)
        if url and url not in images:
            images.append(url)

    cover = _clean(cover_url)
    if cover:
        if cover in images:
            images.remove(cover)
        images.insert(0, cover)

    return images[:5]


@router.post("/api/admin/packages/{slug}/images/upload")
async def upload_curated_package_image_api(
    slug: str,
    file: UploadFile = File(...),
    admin: dict = Depends(require_admin),
):
    package = await get_collection("packages").find_one({"slug": slug}, {"slug": 1})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")
    try:
        result = await upload_package_image(file, package_slug=slug, image_type="gallery")
    except R2StorageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=400, detail="No image uploaded.")
    return {"ok": True, "image": result, "url": result.get("url")}


@router.patch("/api/admin/packages/{slug}/curated")
async def update_curated_package_with_images_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    existing = await get_collection("packages").find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Package not found.")

    payload = await request.json()
    set_data: dict[str, Any] = {"updated_at": _now(), "package_type": "curated_experience", "is_route_valid": True}

    for field in ["name", "subtitle", "vendor_slug", "overview", "category_id"]:
        if field in payload:
            set_data[field] = _clean(payload.get(field))
    if "duration_type" in payload:
        set_data["duration_type"] = _clean_duration_type(payload.get("duration_type"))

    if "experience_theme" in payload or "theme" in payload:
        set_data["experience_theme"] = _clean(payload.get("experience_theme") or payload.get("theme") or "custom")

    if "slug" in payload and _clean(payload.get("slug")) and _clean(payload.get("slug")) != slug:
        set_data["slug"] = await _unique_slug(
            set_data.get("name") or existing.get("name") or slug,
            payload.get("slug"),
            current_slug=slug,
        )

    cover_url = _clean(payload.get("cover_url")) if "cover_url" in payload else _clean(existing.get("cover_url"))
    if "images" in payload or "cover_url" in payload:
        images = _clean_image_list(payload.get("images") if "images" in payload else existing.get("images"), cover_url)
        set_data["images"] = images
        set_data["cover_url"] = cover_url or (images[0] if images else "")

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


def _prepend_curated_image_route() -> None:
    existing_count = len(admin_packages.router.routes)
    for route in router.routes:
        admin_packages.router.routes.append(route)
    new_routes = admin_packages.router.routes[existing_count:]
    old_routes = admin_packages.router.routes[:existing_count]
    admin_packages.router.routes = [*new_routes, *old_routes]


_prepend_curated_image_route()
