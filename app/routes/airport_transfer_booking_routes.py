"""Public airport transfer booking checkout routes.

This module attaches its public routes to the already-included admin_products
router so we can add the booking flow without changing app/main.py routing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_products

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


def _whatsapp_number() -> str:
    return settings.BRO_DEWATA_WHATSAPP_NUMBER.strip().replace("+", "").replace(" ", "")


@router.get("/transportation/airport-transfer/booking", response_class=HTMLResponse, tags=["Airport Transfer Booking"])
async def airport_transfer_booking_page(request: Request):
    return templates.TemplateResponse(
        "public/airport_transfer_booking.html",
        {
            "request": request,
            "title": "Airport Transfer Booking Details - Bro Dewata",
            "description": "Complete your Bali airport transfer booking details before WhatsApp confirmation.",
            "whatsapp_number": _whatsapp_number(),
        },
    )


@router.post("/api/airport-transfer/bookings", tags=["Airport Transfer Booking"])
async def create_airport_transfer_booking(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid booking payload") from exc

    customer = payload.get("customer") or {}
    request_details = payload.get("request_details") or {}
    selected_vehicle = payload.get("selected_vehicle") or {}

    if not customer.get("full_name"):
        raise HTTPException(status_code=422, detail="Full name is required")
    if not customer.get("whatsapp"):
        raise HTTPException(status_code=422, detail="WhatsApp number is required")
    if not request_details:
        raise HTTPException(status_code=422, detail="Trip request details are missing")
    if not selected_vehicle:
        raise HTTPException(status_code=422, detail="Selected vehicle is missing")

    now = datetime.now(timezone.utc)
    booking_code = await _generate_booking_code(now)

    booking_doc = {
        "booking_code": booking_code,
        "service_type": "airport_transfer",
        "status": "pending",
        "customer": customer,
        "flight": payload.get("flight") or {},
        "operational_details": payload.get("operational_details") or {},
        "assistance": payload.get("assistance") or {},
        "request_details": request_details,
        "route": payload.get("route") or {},
        "selected_vehicle": selected_vehicle,
        "selected_stops": payload.get("selected_stops") or [],
        "pricing": payload.get("pricing") or {},
        "notes": payload.get("notes") or "",
        "source": "airport_transfer_booking_page",
        "created_at": now,
        "updated_at": now,
    }

    result = await get_collection("bookings").insert_one(booking_doc)
    booking_doc["_id"] = str(result.inserted_id)

    whatsapp_message = _build_whatsapp_message(booking_doc)
    whatsapp_url = f"https://wa.me/{_whatsapp_number()}?text={quote(whatsapp_message)}"

    return JSONResponse(
        {
            "ok": True,
            "booking_code": booking_code,
            "booking_id": str(result.inserted_id),
            "status": "pending",
            "whatsapp_url": whatsapp_url,
        }
    )


async def _generate_booking_code(now: datetime) -> str:
    prefix = f"BD-AT-{now.strftime('%Y%m%d')}"
    start_of_day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    count = await get_collection("bookings").count_documents(
        {
            "service_type": "airport_transfer",
            "created_at": {"$gte": start_of_day},
        }
    )
    return f"{prefix}-{count + 1:04d}"


def _money(value) -> str:
    try:
        return f"IDR {int(round(float(value))):,}"
    except Exception:
        return "IDR 0"


def _build_whatsapp_message(booking: dict) -> str:
    customer = booking.get("customer") or {}
    req = booking.get("request_details") or {}
    route = booking.get("route") or {}
    vehicle = booking.get("selected_vehicle") or {}
    pricing = booking.get("pricing") or {}
    flight = booking.get("flight") or {}
    ops = booking.get("operational_details") or {}
    stops = booking.get("selected_stops") or []

    pickup = (route.get("pickup") or {}).get("name") or req.get("pickup_name") or "Pickup"
    destination = (route.get("destination") or {}).get("name") or req.get("destination_name") or "Destination"
    stop_names = ", ".join([stop.get("name", "Stop") for stop in stops]) if stops else "No extra stop"

    lines = [
        "Hi Bro Dewata! I have submitted an Airport Transfer booking.",
        f"Booking Code: {booking.get('booking_code')}",
        "",
        f"Name: {customer.get('full_name')}",
        f"WhatsApp: {customer.get('whatsapp')}",
        f"Email: {customer.get('email') or '-'}",
        f"Country: {customer.get('country') or '-'}",
        "",
        f"Transfer Type: {req.get('transfer_type') or '-'}",
        f"Route: {pickup} → {destination}",
        f"Date/Time: {req.get('date') or '-'} {req.get('time') or ''}",
        f"Passengers: {req.get('adults') or '-'} adults, {req.get('children') or 0} children",
        f"Luggage: {req.get('luggage') or '-'} bags",
        f"Vehicle: {vehicle.get('label') or '-'}",
        f"Stops: {stop_names}",
        f"Estimated Total: {_money(pricing.get('total_estimate') or pricing.get('total'))}",
        "",
        f"Flight: {flight.get('flight_number') or '-'} / {flight.get('airline') or '-'}",
        f"Meeting/Pickup Detail: {ops.get('hotel_or_building') or '-'}; {ops.get('meeting_point') or '-'}",
        f"Name Sign: {ops.get('name_sign') or customer.get('full_name') or '-'}",
    ]

    notes = booking.get("notes")
    if notes:
        lines.extend(["", f"Notes: {notes}"])

    return "\n".join(lines)
