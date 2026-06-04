from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_products

router = admin_products.router

VALID_SERVICE_TYPES = {
    "airport_transfer",
    "airport_dropoff",
    "drop_off",
    "tour_6h",
    "tour_12h",
    "rental",
}

VALID_RENTAL_TYPES = {"self_drive", "with_driver"}
VALID_TRANSMISSIONS = {"automatic", "manual"}
VALID_FUELS = {"petrol", "diesel", "hybrid", "electric"}


def _number(value: Any, default: float = 0) -> float:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 0) -> int:
    return int(_number(value, default))


def _clean_list(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    cleaned = []
    seen = set()
    for value in values:
        item = str(value or "").strip()
        if not item or item in seen:
            continue
        cleaned.append(item)
        seen.add(item)
    return cleaned


@router.patch("/api/admin/products/{slug}/rental-settings")
async def update_product_rental_settings(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection("products")
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found.")

    payload = await request.json()
    service_types = [
        str(item).strip()
        for item in payload.get("service_types") or []
        if str(item).strip() in VALID_SERVICE_TYPES
    ]

    rental_payload = payload.get("rental") or {}
    pricing_payload = (payload.get("pricing") or {}).get("rental") or {}

    rental_type = str(rental_payload.get("rental_type") or "self_drive").strip()
    transmission = str(rental_payload.get("transmission") or "automatic").strip()
    fuel = str(rental_payload.get("fuel") or "petrol").strip()

    rental_doc = {
        "rental_type": rental_type if rental_type in VALID_RENTAL_TYPES else "self_drive",
        "transmission": transmission if transmission in VALID_TRANSMISSIONS else "automatic",
        "fuel": fuel if fuel in VALID_FUELS else "petrol",
        "documents_required": _clean_list(rental_payload.get("documents_required") or []),
        "terms": _clean_list(rental_payload.get("terms") or []),
        "is_available_on_request": bool(rental_payload.get("is_available_on_request", True)),
    }

    rental_pricing_doc = {
        "currency": str(pricing_payload.get("currency") or "IDR").strip().upper()[:3],
        "daily_price": _number(pricing_payload.get("daily_price"), 0),
        "unit": "per_day",
        "min_days": max(1, _int(pricing_payload.get("min_days"), 1)),
        "deposit_amount": _number(pricing_payload.get("deposit_amount"), 0),
        "delivery_fee": _number(pricing_payload.get("delivery_fee"), 0),
    }

    now = datetime.now(timezone.utc)
    await collection.update_one(
        {"slug": slug},
        {
            "$set": {
                "service_types": service_types,
                "rental": rental_doc,
                "pricing.rental": rental_pricing_doc,
                "updated_at": now,
            }
        },
    )

    return {
        "ok": True,
        "service_types": service_types,
        "rental": rental_doc,
        "pricing": {"rental": rental_pricing_doc},
    }
