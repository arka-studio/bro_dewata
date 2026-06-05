from fastapi import Form, Request, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from app.core import image_engine
from app.core.database import get_collection
from app.routes import master_data

router = master_data.router


def _parse_price(value: str) -> float:
    if not value or not str(value).strip():
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        return 0.0


def _parse_min_days(value: str) -> int:
    try:
        return max(1, int(float(value)))
    except (TypeError, ValueError):
        return 1


def _tier_pricing(
    currency: str,
    base_price: str,
    price_per_km: str,
    min_charge: str,
    price_6h: str,
    price_12h: str,
    overtime_per_hour: str,
    rental_daily_price: str,
    rental_min_days: str,
    rental_deposit_amount: str,
    rental_delivery_fee: str,
) -> dict:
    return {
        "currency": currency or "IDR",
        "distance": {
            "base_price": _parse_price(base_price),
            "price_per_km": _parse_price(price_per_km),
            "min_charge": _parse_price(min_charge),
        },
        "hourly": {
            "price_6h": _parse_price(price_6h),
            "price_12h": _parse_price(price_12h),
            "overtime_per_hour": _parse_price(overtime_per_hour),
        },
        "rental": {
            "daily_price": _parse_price(rental_daily_price),
            "min_days": _parse_min_days(rental_min_days),
            "deposit_amount": _parse_price(rental_deposit_amount),
            "delivery_fee": _parse_price(rental_delivery_fee),
        },
    }


@router.get("/tiers/{tier_id}/rental-data")
async def get_tier_rental_data(tier_id: str):
    doc = await get_collection("master_tiers").find_one({"id": tier_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Tier not found.")
    pricing = doc.get("pricing") or {}
    return JSONResponse({"ok": True, "rental": pricing.get("rental") or {}})


@router.post("/tiers/register-with-rental", response_class=HTMLResponse)
async def create_tier_with_rental(
    request: Request,
    id: str = Form(...),
    label: str = Form(...),
    description: str = Form(None),
    cover: UploadFile = File(None),
    is_active: str = Form("true"),
    currency: str = Form("IDR"),
    base_price: str = Form("0"),
    price_per_km: str = Form("0"),
    min_charge: str = Form("0"),
    price_6h: str = Form("0"),
    price_12h: str = Form("0"),
    overtime_per_hour: str = Form("0"),
    rental_daily_price: str = Form("0"),
    rental_min_days: str = Form("1"),
    rental_deposit_amount: str = Form("0"),
    rental_delivery_fee: str = Form("0"),
):
    col = get_collection("master_tiers")
    exists = await col.find_one({"id": id})
    if exists:
        raise HTTPException(status_code=400, detail="Tier ID already exists.")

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
    currency: str = Form("IDR"),
    base_price: str = Form("0"),
    price_per_km: str = Form("0"),
    min_charge: str = Form("0"),
    price_6h: str = Form("0"),
    price_12h: str = Form("0"),
    overtime_per_hour: str = Form("0"),
    rental_daily_price: str = Form("0"),
    rental_min_days: str = Form("1"),
    rental_deposit_amount: str = Form("0"),
    rental_delivery_fee: str = Form("0"),
):
    col = get_collection("master_tiers")

    update_data = {
        "label": label,
        "description": description,
        "is_active": is_active.lower() == "true",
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

    if cover and cover.filename:
        update_data["cover_url"] = await image_engine.process_tier_image(cover, tier_id)

    result = await col.update_one({"$or": [{"id": tier_id}, {"_id": tier_id}]}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Tier not found.")

    response = HTMLResponse(status_code=204)
    response.headers["HX-Trigger"] = "tierUpdated"
    return response
