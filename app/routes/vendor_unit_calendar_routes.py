from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from bson import ObjectId
from fastapi import Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_user
from app.core.database import get_collection
from app.routes import vendor_portal

router = vendor_portal.router
templates = Jinja2Templates(directory="app/templates")
BALI_TZ = timezone(timedelta(hours=8))

VALID_STATUSES = {"booked", "maintenance", "blocked", "pending_hold"}
VALID_SERVICE_TYPES = {
    "airport_transfer",
    "airport_dropoff",
    "drop_off",
    "rental",
    "tour_6h",
    "tour_12h",
    "maintenance",
    "manual_block",
}


def _parse_local_datetime(date_value: str, time_value: str) -> datetime:
    date_value = (date_value or "").strip()
    time_value = (time_value or "00:00").strip() or "00:00"
    try:
        parsed = datetime.fromisoformat(f"{date_value}T{time_value}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date or time format.") from exc
    return parsed.replace(tzinfo=BALI_TZ)


def _display_datetime(value) -> str:
    if not value:
        return "-"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(BALI_TZ)
    return value.strftime("%d %b %Y, %H:%M")


def _status_label(value: str) -> str:
    return str(value or "blocked").replace("_", " ").title()


def _service_label(value: str) -> str:
    return str(value or "manual_block").replace("_", " ").replace("6h", "6H").replace("12h", "12H").title()


async def _find_vendor_for_user(user: dict) -> Optional[dict]:
    vendors_col = get_collection("vendors")
    slug = user.get("slug")
    if slug:
        vendor = await vendors_col.find_one({"slug": slug})
        if vendor:
            return vendor
    email = user.get("sub") or user.get("email")
    if email:
        return await vendors_col.find_one({"email": email})
    return None


async def _get_product_for_calendar(product_slug: str, user: dict) -> dict:
    product = await get_collection("products").find_one({"slug": product_slug})
    if not product:
        raise HTTPException(status_code=404, detail="Unit not found.")

    role = user.get("role")
    if role in {"admin", "super_admin"}:
        return product

    vendor = await _find_vendor_for_user(user)
    vendor_slug = (vendor or {}).get("slug") or user.get("slug")
    if not vendor_slug or product.get("vendor_slug") != vendor_slug:
        raise HTTPException(status_code=403, detail="You can only manage your own unit calendar.")
    return product


def _calendar_query(product_slug: str, start_at: Optional[str], end_at: Optional[str], status: str) -> dict:
    query = {"product_slug": product_slug, "is_deleted": {"$ne": True}}
    if status and status != "all":
        query["status"] = status

    if start_at or end_at:
        range_query = {}
        if start_at:
            range_query["$gte"] = _parse_local_datetime(start_at, "00:00")
        if end_at:
            range_query["$lte"] = _parse_local_datetime(end_at, "23:59")
        query["start_at"] = range_query
    return query


@router.get("/experiences/{product_slug}/calendar", response_class=HTMLResponse)
async def unit_calendar_page(
    request: Request,
    product_slug: str,
    start_at: Optional[str] = Query(None),
    end_at: Optional[str] = Query(None),
    status: str = Query("all"),
    success: Optional[str] = Query(None),
    user: dict = Depends(require_user),
):
    product = await _get_product_for_calendar(product_slug, user)
    vendor_slug = product.get("vendor_slug") or ""
    vendor = await get_collection("vendors").find_one({"slug": vendor_slug}) if vendor_slug else None

    query = _calendar_query(product_slug, start_at, end_at, status)
    docs = await get_collection("unit_availability").find(query).sort("start_at", 1).to_list(length=300)

    events = []
    for doc in docs:
        doc["id"] = str(doc.get("_id"))
        doc["status_label"] = _status_label(doc.get("status"))
        doc["service_label"] = _service_label(doc.get("service_type"))
        doc["start_display"] = _display_datetime(doc.get("start_at"))
        doc["end_display"] = _display_datetime(doc.get("end_at"))
        events.append(doc)

    return templates.TemplateResponse(
        "vendor/unit_calendar.html",
        {
            "request": request,
            "user": user,
            "product": product,
            "vendor": vendor,
            "events": events,
            "status_options": ["all", "booked", "maintenance", "blocked", "pending_hold"],
            "service_options": sorted(VALID_SERVICE_TYPES),
            "current_status": status,
            "current_start": start_at or "",
            "current_end": end_at or "",
            "success": success,
            "title": f"Unit Calendar — {product.get('name') or product_slug}",
        },
    )


@router.post("/experiences/{product_slug}/calendar/block")
async def create_unit_calendar_block(
    product_slug: str,
    start_date: str = Form(...),
    start_time: str = Form(...),
    end_date: str = Form(...),
    end_time: str = Form(...),
    status: str = Form("blocked"),
    service_type: str = Form("manual_block"),
    reason: str = Form(""),
    user: dict = Depends(require_user),
):
    product = await _get_product_for_calendar(product_slug, user)
    status = status if status in VALID_STATUSES else "blocked"
    service_type = service_type if service_type in VALID_SERVICE_TYPES else "manual_block"

    start_dt = _parse_local_datetime(start_date, start_time)
    end_dt = _parse_local_datetime(end_date, end_time)
    if end_dt <= start_dt:
        raise HTTPException(status_code=400, detail="End time must be after start time.")

    overlap = await get_collection("unit_availability").find_one(
        {
            "product_slug": product_slug,
            "is_deleted": {"$ne": True},
            "status": {"$in": ["booked", "maintenance", "blocked", "pending_hold"]},
            "start_at": {"$lt": end_dt},
            "end_at": {"$gt": start_dt},
        }
    )
    if overlap:
        raise HTTPException(status_code=409, detail="This unit already has an availability block in that time range.")

    now = datetime.now(timezone.utc)
    doc = {
        "vendor_slug": product.get("vendor_slug"),
        "product_slug": product_slug,
        "unit_name": product.get("name") or product_slug,
        "status": status,
        "service_type": service_type,
        "start_at": start_dt,
        "end_at": end_dt,
        "reason": reason.strip(),
        "booking_code": None,
        "source": "vendor_manual_calendar",
        "created_by_role": user.get("role"),
        "created_by_email": user.get("sub") or user.get("email"),
        "created_by_vendor": product.get("vendor_slug"),
        "created_at": now,
        "updated_at": now,
        "is_deleted": False,
    }
    await get_collection("unit_availability").insert_one(doc)
    return RedirectResponse(
        url=f"/admin/vendor/experiences/{product_slug}/calendar?success=Calendar+block+created.",
        status_code=303,
    )


@router.post("/experiences/{product_slug}/calendar/{event_id}/delete")
async def delete_unit_calendar_block(
    product_slug: str,
    event_id: str,
    user: dict = Depends(require_user),
):
    await _get_product_for_calendar(product_slug, user)
    try:
        oid = ObjectId(event_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid calendar event id.") from exc

    result = await get_collection("unit_availability").update_one(
        {"_id": oid, "product_slug": product_slug},
        {
            "$set": {
                "is_deleted": True,
                "deleted_at": datetime.now(timezone.utc),
                "deleted_by_role": user.get("role"),
                "deleted_by_email": user.get("sub") or user.get("email"),
            }
        },
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Calendar event not found.")

    return RedirectResponse(
        url=f"/admin/vendor/experiences/{product_slug}/calendar?success=Calendar+block+removed.",
        status_code=303,
    )
