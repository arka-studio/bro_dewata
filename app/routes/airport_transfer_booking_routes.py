"""Public transportation booking checkout routes.

This module attaches its public routes to the already-included admin_products
router so we can add the booking flow without changing app/main.py routing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.core.user_session import require_customer_user, require_customer_user_api
from app.routes import admin_products
from app.services.customer_profile_service import (
    apply_customer_prefill,
    customer_prefill,
    customer_snapshot,
    load_customer_profile,
)
from app.services.passenger_luggage_validation import (
    PassengerLuggageValidationError,
    validate_passenger_luggage,
)

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


SERVICE_PREFIX = {
    "airport_transfer": "AT",
    "private_drop_off": "DO",
}

SERVICE_LABEL = {
    "airport_transfer": "Airport Transfer",
    "private_drop_off": "Private Drop Off",
}


def _whatsapp_number() -> str:
    return settings.BRO_DEWATA_WHATSAPP_NUMBER.strip().replace("+", "").replace(" ", "")


def _normalize_service_type(value: str | None) -> str:
    service_type = (value or "airport_transfer").strip()
    if service_type not in SERVICE_PREFIX:
        return "airport_transfer"
    return service_type


@router.get("/transportation/airport-transfer/booking", response_class=HTMLResponse, tags=["Transportation Booking"])
async def airport_transfer_booking_page(
    request: Request,
    current_user: dict = Depends(require_customer_user),
):
    profile = await load_customer_profile(current_user)
    return templates.TemplateResponse(
        "public/airport_transfer_booking.html",
        {
            "request": request,
            "title": "Transportation Booking Details - Bro Dewata",
            "description": "Complete your Bro Dewata transport booking details before WhatsApp confirmation.",
            "whatsapp_number": _whatsapp_number(),
            "current_user": current_user,
            "customer_profile": profile,
            "customer_prefill": customer_prefill(current_user, profile),
        },
    )


@router.get("/transportation/booking", response_class=HTMLResponse, tags=["Transportation Booking"])
async def transportation_booking_page(
    request: Request,
    current_user: dict = Depends(require_customer_user),
):
    return await airport_transfer_booking_page(request, current_user)


@router.post("/api/airport-transfer/bookings", tags=["Transportation Booking"])
async def create_airport_transfer_booking(
    request: Request,
    current_user: dict = Depends(require_customer_user_api),
):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid booking payload") from exc

    profile = await load_customer_profile(current_user)
    prefill = customer_prefill(current_user, profile)
    customer = apply_customer_prefill(payload.get("customer") or {}, prefill)

    request_details = payload.get("request_details") or {}
    selected_vehicle = payload.get("selected_vehicle") or {}
    service_type = _normalize_service_type(payload.get("service_type") or request_details.get("service_type"))

    if not customer.get("full_name"):
        raise HTTPException(status_code=422, detail="Full name is required")
    if not customer.get("whatsapp"):
        raise HTTPException(status_code=422, detail="WhatsApp number is required")
    if not request_details:
        raise HTTPException(status_code=422, detail="Trip request details are missing")
    if not selected_vehicle:
        raise HTTPException(status_code=422, detail="Selected vehicle is missing")

    try:
        adults, luggage = validate_passenger_luggage(
            request_details.get("adults", 1),
            request_details.get("luggage", 0),
        )
    except PassengerLuggageValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    request_details["adults"] = adults
    request_details["luggage"] = luggage

    now = datetime.now(timezone.utc)
    booking_code = await _generate_booking_code(now, service_type)
    customer_fields = customer_snapshot(current_user, customer, prefill)

    booking_doc = {
        "booking_code": booking_code,
        "service_type": service_type,
        "status": "pending_payment",
        "payment_status": "unpaid",
        **customer_fields,
        "flight": payload.get("flight") or {},
        "operational_details": payload.get("operational_details") or {},
        "assistance": payload.get("assistance") or {},
        "request_details": request_details,
        "route": payload.get("route") or {},
        "selected_vehicle": selected_vehicle,
        "selected_stops": payload.get("selected_stops") or [],
        "pricing": payload.get("pricing") or {},
        "notes": payload.get("notes") or "",
        "source": "transportation_booking_page",
        "created_at": now,
        "updated_at": now,
    }

    result = await get_collection("bookings").insert_one(booking_doc)
    booking_doc["_id"] = str(result.inserted_id)

    whatsapp_message = _build_whatsapp_message(booking_doc)
    whatsapp_url = f"https://wa.me/{_whatsapp_number()}?text={quote(whatsapp_message)}"
    payment_method_url = f"/bookings/{result.inserted_id}/payment-method"

    await get_collection("bookings").update_one(
        {"_id": result.inserted_id},
        {
            "$set": {
                "whatsapp_url": whatsapp_url,
                "payment_method_url": payment_method_url,
                "updated_at": now,
            }
        },
    )

    return JSONResponse(
        {
            "ok": True,
            "booking_code": booking_code,
            "booking_id": str(result.inserted_id),
            "status": "pending_payment",
            "payment_status": "unpaid",
            "whatsapp_url": whatsapp_url,
            "payment_method_url": payment_method_url,
            # Kept for compatibility with older frontend code, but now points to
            # Bro Dewata's own payment-method page instead of directly to Snap.
            "payment_status_url": payment_method_url,
            "payment_redirect_url": payment_method_url,
            "snap_token": None,
            "payment_code": None,
        }
    )


async def _generate_booking_code(now: datetime, service_type: str) -> str:
    prefix = f"BD-{SERVICE_PREFIX.get(service_type, 'AT')}-{now.strftime('%Y%m%d')}"
    start_of_day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    count = await get_collection("bookings").count_documents(
        {
            "service_type": service_type,
            "created_at": {"$gte": start_of_day},
        }
    )
    return f"{prefix}-{count + 1:04d}"


def _money(value) -> str:
    try:
        return f"IDR {int(round(float(value))):,}"
    except Exception:
        return "IDR 0"


def _payment_amount(booking: dict) -> int:
    pricing = booking.get("pricing") or {}
    for key in ["total_estimate", "total", "final_amount", "amount"]:
        try:
            value = float(pricing.get(key) or 0)
            if value > 0:
                return int(round(value))
        except Exception:
            continue
    return 0


def _payment_item_details(booking: dict, total_amount: int) -> list[dict]:
    service_type = _normalize_service_type(booking.get("service_type"))
    vehicle = booking.get("selected_vehicle") or {}
    label = SERVICE_LABEL.get(service_type, "Bro Dewata Transport")
    vehicle_label = vehicle.get("label") or vehicle.get("name") or "Private Vehicle"
    return [
        {
            "id": service_type,
            "name": f"{label} - {vehicle_label}",
            "price": total_amount,
            "quantity": 1,
        }
    ]


def _build_whatsapp_message(booking: dict) -> str:
    service_type = _normalize_service_type(booking.get("service_type"))
    if service_type == "private_drop_off":
        return _build_drop_off_whatsapp_message(booking)
    return _build_airport_transfer_whatsapp_message(booking)


def _common_booking_parts(booking: dict):
    customer = booking.get("customer") or {}
    req = booking.get("request_details") or {}
    route = booking.get("route") or {}
    vehicle = booking.get("selected_vehicle") or {}
    pricing = booking.get("pricing") or {}
    ops = booking.get("operational_details") or {}
    pickup = (route.get("pickup") or {}).get("name") or req.get("pickup_name") or "Pickup"
    destination = (route.get("destination") or {}).get("name") or req.get("destination_name") or "Destination"
    return customer, req, route, vehicle, pricing, ops, pickup, destination


def _build_airport_transfer_whatsapp_message(booking: dict) -> str:
    customer, req, route, vehicle, pricing, ops, pickup, destination = _common_booking_parts(booking)
    flight = booking.get("flight") or {}
    stops = booking.get("selected_stops") or []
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


def _build_drop_off_whatsapp_message(booking: dict) -> str:
    customer, req, route, vehicle, pricing, ops, pickup, destination = _common_booking_parts(booking)

    lines = [
        "Hi Bro Dewata! I have submitted a Private Drop Off booking.",
        f"Booking Code: {booking.get('booking_code')}",
        "",
        f"Name: {customer.get('full_name')}",
        f"WhatsApp: {customer.get('whatsapp')}",
        f"Email: {customer.get('email') or '-'}",
        f"Country: {customer.get('country') or '-'}",
        "",
        "Service: Private Drop Off",
        f"Route: {pickup} → {destination}",
        f"Date/Time: {req.get('date') or '-'} {req.get('time') or ''}",
        f"Passengers: {req.get('adults') or '-'} adults, {req.get('children') or 0} children",
        f"Luggage: {req.get('luggage') or '-'} bags",
        f"Vehicle: {vehicle.get('label') or '-'}",
        f"Distance: {route.get('distance_text') or '-'}",
        f"Duration: {route.get('duration_text') or '-'}",
        f"Estimated Total: {_money(pricing.get('total_estimate') or pricing.get('total'))}",
        "",
        f"Pickup Detail: {ops.get('pickup_detail') or ops.get('hotel_or_building') or '-'}",
        f"Drop-off Detail: {ops.get('dropoff_detail') or ops.get('meeting_point') or '-'}",
    ]

    notes = booking.get("notes")
    if notes:
        lines.extend(["", f"Notes: {notes}"])

    return "\n".join(lines)
