"""Admin routes for marking properties as Bro Dewata partners."""

from __future__ import annotations

from datetime import datetime, timezone
from math import ceil
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from app.core.auth import require_admin
from app.core.database import get_collection


router = APIRouter()
VALID_PARTNER_FILTERS = {"all", "partner", "non_partner"}
CLOSED_BUSINESS_STATUSES = {"CLOSED", "CLOSED_PERMANENTLY"}


def _coordinates_for(property_doc: dict[str, Any]) -> list[float] | None:
    """Return a valid [longitude, latitude] pair from supported property fields."""
    candidates = [
        (property_doc.get("location") or {}).get("coordinates"),
        property_doc.get("coordinates"),
        (property_doc.get("koordinat") or {}).get("coordinates"),
    ]
    for candidate in candidates:
        if not isinstance(candidate, (list, tuple)) or len(candidate) != 2:
            continue
        try:
            longitude = float(candidate[0])
            latitude = float(candidate[1])
        except (TypeError, ValueError):
            continue
        if -180 <= longitude <= 180 and -90 <= latitude <= 90:
            return [longitude, latitude]
    return None


def _business_status_for(property_doc: dict[str, Any]) -> str:
    source = property_doc.get("source") or {}
    return str(source.get("business_status") or property_doc.get("business_status") or "").strip().upper()


def _has_google_place_reference(property_doc: dict[str, Any]) -> bool:
    source = property_doc.get("source") or {}
    return bool(str(source.get("place_id") or "").strip() or str(source.get("google_maps_url") or "").strip())


def _validate_partner_activation(property_doc: dict[str, Any]) -> list[float]:
    coordinates = _coordinates_for(property_doc)
    if not coordinates:
        raise HTTPException(
            status_code=422,
            detail="Koordinat property wajib tersedia sebelum dijadikan mitra.",
        )

    business_status = _business_status_for(property_doc)
    if business_status in CLOSED_BUSINESS_STATUSES:
        raise HTTPException(
            status_code=422,
            detail="Bisnis yang sudah tutup permanen tidak dapat dijadikan mitra.",
        )
    return coordinates


def _admin_identity(admin: Any) -> str:
    if isinstance(admin, dict):
        for key in ("email", "uid", "id", "username", "name"):
            value = admin.get(key)
            if value:
                return str(value)
    return "admin"


def _partner_response(property_doc: dict[str, Any]) -> dict[str, Any]:
    partner = property_doc.get("partner_visibility") or {}

    def serialize_datetime(value: Any) -> Any:
        return value.isoformat() if isinstance(value, datetime) else value

    return {
        "slug": property_doc.get("slug"),
        "is_partner": partner.get("is_partner") is True,
        "activated_at": serialize_datetime(partner.get("activated_at")),
        "deactivated_at": serialize_datetime(partner.get("deactivated_at")),
        "updated_at": serialize_datetime(partner.get("updated_at")),
        "updated_by": partner.get("updated_by"),
        "checks": {
            "coordinates": _coordinates_for(property_doc) is not None,
            "google_place": _has_google_place_reference(property_doc),
            "business_status": _business_status_for(property_doc) or None,
        },
    }


async def _property_items_with_partner_status() -> list[dict[str, Any]]:
    # Import lazily to avoid circular imports while app.routes is initialized.
    from app.routes import admin_products as admin_products_routes

    items = await admin_products_routes._list_items_for_source("properties", "all")
    slugs = [item.get("slug") for item in items if item.get("slug")]
    if not slugs:
        return items

    docs = await get_collection("properties").find({"slug": {"$in": slugs}}).to_list(length=len(slugs))
    partner_slugs = {
        str(doc.get("slug"))
        for doc in docs
        if (doc.get("partner_visibility") or {}).get("is_partner") is True
    }
    for item in items:
        item["is_partner"] = str(item.get("slug")) in partner_slugs
    return items


@router.get("/admin/properties", response_class=HTMLResponse)
async def admin_properties_list_with_partner_filter(
    request: Request,
    status: str = Query("all"),
    partner: str = Query("all"),
    search: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
):
    if status not in {"all", "published", "hidden"}:
        raise HTTPException(status_code=400, detail="Invalid status filter.")
    if partner not in VALID_PARTNER_FILTERS:
        raise HTTPException(status_code=400, detail="Invalid partner filter.")

    from app.routes import admin_products as admin_products_routes

    all_items = await _property_items_with_partner_status()
    counts = {
        "all": len(all_items),
        "published": sum(1 for item in all_items if item.get("is_listing_published") is True),
        "hidden": sum(1 for item in all_items if item.get("is_listing_published") is not True),
    }

    items = all_items
    if status == "published":
        items = [item for item in items if item.get("is_listing_published") is True]
    elif status == "hidden":
        items = [item for item in items if item.get("is_listing_published") is not True]

    if search:
        needle = search.lower().strip()
        items = [
            item
            for item in items
            if needle in (item.get("name") or "").lower()
            or needle in (item.get("slug") or "").lower()
        ]

    partner_counts = {
        "all": len(items),
        "partner": sum(1 for item in items if item.get("is_partner") is True),
        "non_partner": sum(1 for item in items if item.get("is_partner") is not True),
    }
    if partner == "partner":
        items = [item for item in items if item.get("is_partner") is True]
    elif partner == "non_partner":
        items = [item for item in items if item.get("is_partner") is not True]

    items.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
    total_items = len(items)
    total_pages = max(1, ceil(total_items / limit))
    current_page = min(page, total_pages)
    start = (current_page - 1) * limit
    page_items = items[start : start + limit]

    pagination = {
        "page": current_page,
        "limit": limit,
        "total_items": total_items,
        "total_pages": total_pages,
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "prev_page": current_page - 1,
        "next_page": current_page + 1,
        "start_item": start + 1 if total_items else 0,
        "end_item": min(start + limit, total_items),
        "page_items": admin_products_routes.get_pagination_items(current_page, total_pages),
    }

    return admin_products_routes.templates.TemplateResponse(
        "admin/products/list.html",
        {
            "request": request,
            "title": "Admin Properties - Bro Dewata Admin",
            "admin": admin,
            "items": page_items,
            "current_status": status,
            "current_popular": "all",
            "current_partner": partner,
            "partner_counts": partner_counts,
            "search": search,
            "kind": "properties",
            "pagination": pagination,
            "counts": counts,
        },
    )


@router.patch("/api/admin/properties/{slug}/partner")
async def update_property_partner_status(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection("properties")
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Property not found.")

    payload = await request.json()
    is_partner = payload.get("is_partner")
    if not isinstance(is_partner, bool):
        raise HTTPException(status_code=400, detail="is_partner must be a boolean.")

    now = datetime.now(timezone.utc)
    current_partner = existing.get("partner_visibility") or {}
    currently_active = current_partner.get("is_partner") is True
    set_data: dict[str, Any] = {
        "partner_visibility.is_partner": is_partner,
        "partner_visibility.updated_at": now,
        "partner_visibility.updated_by": _admin_identity(admin),
        "updated_at": now,
    }

    if is_partner:
        _validate_partner_activation(existing)
        set_data["partner_visibility.activated_at"] = (
            current_partner.get("activated_at") if currently_active else now
        )
        set_data["partner_visibility.deactivated_at"] = None
    else:
        set_data["partner_visibility.deactivated_at"] = (
            current_partner.get("deactivated_at") if not currently_active and current_partner.get("deactivated_at") else now
        )

    await collection.update_one({"slug": slug}, {"$set": set_data})
    updated = await collection.find_one({"slug": slug})
    if not updated:
        raise HTTPException(status_code=404, detail="Property not found after update.")
    return _partner_response(updated)


# Import after the partner router is fully defined. The patch attaches Google Places
# and image-request endpoints to the existing admin_products router.
from app.routes import admin_property_google_places_patch  # noqa: E402,F401
