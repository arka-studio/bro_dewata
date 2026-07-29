from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from app.core import image_engine
from app.core.database import get_collection
from app.routes import master_data

router = master_data.router

MAX_CAPACITY_VALUE = 50
DEFAULT_CAPACITY = {"max_pax": 4, "max_luggage": 2}
LEGACY_CAPACITY_BY_TIER = {
    "standard": {"max_pax": 4, "max_luggage": 2},
    "standart": {"max_pax": 4, "max_luggage": 2},
    "premium": {"max_pax": 6, "max_luggage": 4},
    "luxury": {"max_pax": 4, "max_luggage": 3},
}

# Ensure fresh databases seed tiers with a complete capacity structure.
for _seed_tier in getattr(master_data, "_DEFAULT_TIERS", []):
    _seed_id = str(_seed_tier.get("id") or "").strip().lower()
    _seed_tier.setdefault(
        "capacity",
        dict(LEGACY_CAPACITY_BY_TIER.get(_seed_id, DEFAULT_CAPACITY)),
    )


def _parse_price(value: str | float | int | None) -> float:
    if value is None or not str(value).strip():
        return 0.0
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 0.0


def _parse_min_days(value: str | float | int | None) -> int:
    try:
        return max(1, int(float(value)))
    except (TypeError, ValueError):
        return 1


def _parse_capacity(value: str | int | None, field_name: str, minimum: int) -> int:
    raw = "" if value is None else str(value).strip()
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=422,
            detail=f"{field_name} must be a whole number.",
        )

    if parsed < minimum or parsed > MAX_CAPACITY_VALUE:
        raise HTTPException(
            status_code=422,
            detail=f"{field_name} must be between {minimum} and {MAX_CAPACITY_VALUE}.",
        )
    return parsed


def _tier_pricing(
    currency: str,
    base_price: str,
    price_per_km: str,
    min_charge: str,
    price_6h: str,
    price_12h: str,
    overtime_per_hour: str,
    rental_daily_price: str | None,
    rental_min_days: str | None,
    rental_deposit_amount: str | None,
    rental_delivery_fee: str | None,
    existing_pricing: dict | None = None,
) -> dict:
    existing = dict(existing_pricing or {})

    distance = dict(existing.get("distance") or {})
    distance.update(
        {
            "base_price": _parse_price(base_price),
            "price_per_km": _parse_price(price_per_km),
            "min_charge": _parse_price(min_charge),
        }
    )

    hourly = dict(existing.get("hourly") or {})
    hourly.update(
        {
            "price_6h": _parse_price(price_6h),
            "price_12h": _parse_price(price_12h),
            "overtime_per_hour": _parse_price(overtime_per_hour),
        }
    )

    existing_rental = dict(existing.get("rental") or {})
    rental_fields = (
        rental_daily_price,
        rental_min_days,
        rental_deposit_amount,
        rental_delivery_fee,
    )
    if any(value is not None for value in rental_fields):
        rental = {
            "daily_price": _parse_price(
                rental_daily_price
                if rental_daily_price is not None
                else existing_rental.get("daily_price", 0)
            ),
            "min_days": _parse_min_days(
                rental_min_days
                if rental_min_days is not None
                else existing_rental.get("min_days", 1)
            ),
            "deposit_amount": _parse_price(
                rental_deposit_amount
                if rental_deposit_amount is not None
                else existing_rental.get("deposit_amount", 0)
            ),
            "delivery_fee": _parse_price(
                rental_delivery_fee
                if rental_delivery_fee is not None
                else existing_rental.get("delivery_fee", 0)
            ),
        }
    else:
        rental = existing_rental or {
            "daily_price": 0.0,
            "min_days": 1,
            "deposit_amount": 0.0,
            "delivery_fee": 0.0,
        }

    pricing = existing
    pricing.update(
        {
            "currency": currency or existing.get("currency") or "IDR",
            "distance": distance,
            "hourly": hourly,
            "rental": rental,
        }
    )
    return pricing


@router.get("/tiers/{tier_id}/rental-data")
async def get_tier_rental_data(tier_id: str):
    doc = await get_collection("master_tiers").find_one({"id": tier_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Tier not found.")
    pricing = doc.get("pricing") or {}
    return JSONResponse(
        {
            "ok": True,
            "rental": pricing.get("rental") or {},
            "capacity": doc.get("capacity") or {},
        }
    )


@router.post("/tiers/register-with-rental", response_class=HTMLResponse)
async def create_tier_with_rental(
    request: Request,
    id: str = Form(...),
    label: str = Form(...),
    description: str = Form(None),
    cover: UploadFile = File(None),
    is_active: str = Form("true"),
    max_pax: str = Form("4"),
    max_luggage: str = Form("2"),
    currency: str = Form("IDR"),
    base_price: str = Form("0"),
    price_per_km: str = Form("0"),
    min_charge: str = Form("0"),
    price_6h: str = Form("0"),
    price_12h: str = Form("0"),
    overtime_per_hour: str = Form("0"),
    rental_daily_price: str | None = Form(None),
    rental_min_days: str | None = Form(None),
    rental_deposit_amount: str | None = Form(None),
    rental_delivery_fee: str | None = Form(None),
):
    col = get_collection("master_tiers")
    exists = await col.find_one({"id": id})
    if exists:
        raise HTTPException(status_code=400, detail="Tier ID already exists.")

    capacity = {
        "max_pax": _parse_capacity(max_pax, "Maximum passengers", 1),
        "max_luggage": _parse_capacity(max_luggage, "Maximum luggage", 0),
    }

    cover_url = None
    if cover and cover.filename:
        cover_url = await image_engine.process_tier_image(cover, id)

    await col.insert_one(
        {
            "id": id,
            "label": label,
            "description": description,
            "cover_url": cover_url,
            "is_active": is_active.lower() == "true",
            "capacity": capacity,
            "pricing": _tier_pricing(
                currency,
                base_price,
                price_per_km,
                min_charge,
                price_6h,
                price_12h,
                overtime_per_hour,
                rental_daily_price,
                rental_min_days,
                rental_deposit_amount,
                rental_delivery_fee,
            ),
        }
    )

    response = HTMLResponse(status_code=204)
    response.headers["HX-Trigger"] = "tierAdded"
    return response


@router.post("/tiers/{tier_id}/update-with-rental", response_class=HTMLResponse)
async def update_tier_with_rental(
    request: Request,
    tier_id: str,
    label: str = Form(...),
    description: str = Form(None),
    cover: UploadFile = File(None),
    is_active: str = Form("true"),
    max_pax: str = Form("4"),
    max_luggage: str = Form("2"),
    currency: str = Form("IDR"),
    base_price: str = Form("0"),
    price_per_km: str = Form("0"),
    min_charge: str = Form("0"),
    price_6h: str = Form("0"),
    price_12h: str = Form("0"),
    overtime_per_hour: str = Form("0"),
    rental_daily_price: str | None = Form(None),
    rental_min_days: str | None = Form(None),
    rental_deposit_amount: str | None = Form(None),
    rental_delivery_fee: str | None = Form(None),
):
    col = get_collection("master_tiers")
    query = {"$or": [{"id": tier_id}, {"_id": tier_id}]}
    existing = await col.find_one(query)
    if not existing:
        raise HTTPException(status_code=404, detail="Tier not found.")

    update_data = {
        "label": label,
        "description": description,
        "is_active": is_active.lower() == "true",
        "capacity": {
            "max_pax": _parse_capacity(max_pax, "Maximum passengers", 1),
            "max_luggage": _parse_capacity(max_luggage, "Maximum luggage", 0),
        },
        "pricing": _tier_pricing(
            currency,
            base_price,
            price_per_km,
            min_charge,
            price_6h,
            price_12h,
            overtime_per_hour,
            rental_daily_price,
            rental_min_days,
            rental_deposit_amount,
            rental_delivery_fee,
            existing_pricing=existing.get("pricing") or {},
        ),
    }

    if cover and cover.filename:
        update_data["cover_url"] = await image_engine.process_tier_image(cover, tier_id)

    result = await col.update_one(query, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Tier not found.")

    response = HTMLResponse(status_code=204)
    response.headers["HX-Trigger"] = "tierUpdated"
    return response
