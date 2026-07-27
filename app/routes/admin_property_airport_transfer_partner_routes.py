"""Admin API for Airport Transfer partner placement settings."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes.admin_property_partner_routes import (
    _admin_identity,
    _validate_partner_activation,
)
from app.services.airport_transfer_partner_stops import PROPERTY_TYPES_BY_STOP_CATEGORY


router = APIRouter()
VALID_PARTNER_TIERS = {1, 2}
MIN_PRIORITY = 0
MAX_PRIORITY = 10_000
MIN_AIRPORT_TRANSFER_RATING = 4.0
SUPPORTED_PROPERTY_TYPES = {
    property_type
    for property_types in PROPERTY_TYPES_BY_STOP_CATEGORY.values()
    for property_type in property_types
}


def _float_value(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalized_airport_transfer_config(property_doc: dict[str, Any]) -> dict[str, Any]:
    partner = property_doc.get("partner_visibility") or {}
    config = partner.get("airport_transfer") or {}

    raw_tier = config.get("tier", 1)
    try:
        tier = int(raw_tier)
    except (TypeError, ValueError):
        tier = 1
    if tier not in VALID_PARTNER_TIERS:
        tier = 1

    try:
        priority = int(config.get("priority") or 0)
    except (TypeError, ValueError):
        priority = 0
    priority = max(MIN_PRIORITY, min(MAX_PRIORITY, priority))

    return {
        "enabled": config.get("enabled") is not False,
        "tier": tier,
        "priority": priority,
        "updated_at": config.get("updated_at"),
        "updated_by": config.get("updated_by"),
    }


def _validate_airport_transfer_activation(property_doc: dict[str, Any]) -> None:
    partner = property_doc.get("partner_visibility") or {}
    if partner.get("is_partner") is not True:
        raise HTTPException(
            status_code=422,
            detail="Aktifkan Kemitraan Bro Dewata terlebih dahulu.",
        )

    _validate_partner_activation(property_doc)

    if property_doc.get("is_published") is not True:
        raise HTTPException(
            status_code=422,
            detail="Property harus published sebelum aktif di Airport Transfer.",
        )

    property_type = str(
        property_doc.get("tipe_produk") or property_doc.get("category_id") or ""
    ).strip().lower().replace("-", "_").replace(" ", "_")
    if property_type not in SUPPORTED_PROPERTY_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Tipe produk '{property_type or '-'}' belum didukung sebagai kategori Airport Transfer.",
        )

    source = property_doc.get("source") or {}
    if not str(source.get("place_id") or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Google Place ID wajib tersedia sebelum aktif di Airport Transfer.",
        )

    rating = _float_value(
        source.get("rating")
        if source.get("rating") is not None
        else property_doc.get("rating")
    )
    if rating is None or rating < MIN_AIRPORT_TRANSFER_RATING:
        raise HTTPException(
            status_code=422,
            detail=f"Rating minimal Airport Transfer adalah {MIN_AIRPORT_TRANSFER_RATING:.1f}.",
        )


def _serialize_config(config: dict[str, Any]) -> dict[str, Any]:
    result = dict(config)
    value = result.get("updated_at")
    if isinstance(value, datetime):
        result["updated_at"] = value.isoformat()
    return result


def _settings_response(property_doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "slug": property_doc.get("slug"),
        "is_partner": (property_doc.get("partner_visibility") or {}).get("is_partner") is True,
        "airport_transfer": _serialize_config(
            _normalized_airport_transfer_config(property_doc)
        ),
    }


@router.get("/api/admin/properties/{slug}/partner/airport-transfer")
async def get_property_airport_transfer_partner(
    slug: str,
    admin: dict = Depends(require_admin),
):
    property_doc = await get_collection("properties").find_one({"slug": slug})
    if not property_doc:
        raise HTTPException(status_code=404, detail="Property not found.")
    return _settings_response(property_doc)


@router.patch("/api/admin/properties/{slug}/partner/airport-transfer")
async def update_property_airport_transfer_partner(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection("properties")
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Property not found.")

    payload = await request.json()
    current = _normalized_airport_transfer_config(existing)

    enabled = payload.get("enabled", current["enabled"])
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=400, detail="enabled must be a boolean.")

    raw_tier = payload.get("tier", current["tier"])
    if isinstance(raw_tier, bool):
        raise HTTPException(status_code=400, detail="tier must be 1 or 2.")
    try:
        tier = int(raw_tier)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="tier must be 1 or 2.")
    if tier not in VALID_PARTNER_TIERS:
        raise HTTPException(status_code=400, detail="tier must be 1 or 2.")

    raw_priority = payload.get("priority", current["priority"])
    if isinstance(raw_priority, bool):
        raise HTTPException(status_code=400, detail="priority must be an integer.")
    try:
        priority = int(raw_priority)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="priority must be an integer.")
    if not MIN_PRIORITY <= priority <= MAX_PRIORITY:
        raise HTTPException(
            status_code=400,
            detail=f"priority must be between {MIN_PRIORITY} and {MAX_PRIORITY}.",
        )

    if enabled:
        _validate_airport_transfer_activation(existing)

    now = datetime.now(timezone.utc)
    set_data = {
        "partner_visibility.airport_transfer.enabled": enabled,
        "partner_visibility.airport_transfer.tier": tier,
        "partner_visibility.airport_transfer.priority": priority,
        "partner_visibility.airport_transfer.updated_at": now,
        "partner_visibility.airport_transfer.updated_by": _admin_identity(admin),
        "updated_at": now,
    }
    await collection.update_one({"slug": slug}, {"$set": set_data})

    updated = await collection.find_one({"slug": slug})
    if not updated:
        raise HTTPException(status_code=404, detail="Property not found after update.")

    return _settings_response(updated)
