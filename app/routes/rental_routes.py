from urllib.parse import quote

from datetime import datetime, timedelta, timezone
from bson import ObjectId
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.core.user_session import get_current_customer_user, get_current_customer_user_api
from app.routes import admin_products
from app.services.customer_profile_service import (
    apply_customer_prefill,
    customer_prefill,
    customer_snapshot,
    load_customer_profile,
)
from app.services.rental_availability_service import (
    RentalAvailabilityConflict,
    RentalAvailabilityError,
    attach_locks_to_booking,
    calendar_unavailable_dates,
    hold_unit_dates,
    lock_payload_for_booking,
    parse_rental_period,
    release_request_locks,
    rental_blocked_dates,
)
from app.services.rental_pricing_service import (
    RentalPricingError,
    RentalPricingPolicy,
    calculate_rental_pricing,
    rental_payment_item_details,
)
from app.services.rental_delivery_zone_service import match_delivery_zone

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

RENTAL_INCLUDE_RETURN_DAY = True


def _whatsapp_number() -> str:
    return settings.BRO_DEWATA_WHATSAPP_NUMBER.strip().replace("+", "").replace(" ", "")


def _image_url(value):
    if not value:
        return "/static/uploads/units/tier-standart-b04bf6.webp"
    if value.startswith(("http://", "https://", "/")):
        return value
    return f"/{value}"


def _gallery_urls(product: dict) -> list[str]:
    media = product.get("media") or {}
    urls: list[str] = []
    for item in media.get("rental_images") or []:
        value = item.get("url") if isinstance(item, dict) else item
        if value:
            urls.append(_image_url(str(value)))
    return urls


def _money(value) -> str:
    try:
        amount = float(value or 0)
        if amount <= 0:
            return "On request"
        return f"USD {int(round(amount)):,}"
    except Exception:
        return "On request"


def _label(value, fallback="On request") -> str:
    if not value:
        return fallback
    return str(value).replace("_", " ").replace("-", " ").title()


def _availability_url(unit_name: str) -> str:
    message = f"Hi Bro Dewata! I want to check rental availability for {unit_name}."
    return f"https://wa.me/{_whatsapp_number()}?text={quote(message)}"


def _rental_unit(product: dict, tier_by_id: dict) -> dict:
    transport = product.get("transport") or {}
    specs = transport.get("specifications") or {}
    rental = product.get("rental") or {}
    product_pricing = product.get("pricing") or {}
    product_rental_pricing = product_pricing.get("rental") or {}

    tier_id = transport.get("tier") or ""
    tier = tier_by_id.get(tier_id) or {}
    tier_pricing = tier.get("pricing") or {}
    tier_rental_pricing = tier_pricing.get("rental") or {}

    daily_price = tier_rental_pricing.get("daily_price") or product_rental_pricing.get("daily_price") or 0
    min_days = tier_rental_pricing.get("min_days") or product_rental_pricing.get("min_days") or 1
    deposit_amount = tier_rental_pricing.get("deposit_amount") or product_rental_pricing.get("deposit_amount") or 100
    delivery_fee = tier_rental_pricing.get("delivery_fee") or product_rental_pricing.get("delivery_fee") or 0

    pricing_currency = str(product_rental_pricing.get("currency") or tier_rental_pricing.get("currency") or tier_pricing.get("currency") or "USD").upper()
    daily_price_val = float(daily_price or 0.0)

    if pricing_currency == "USD":
        daily_price_idr = daily_price_val * 16200.0
    else:
        daily_price_idr = daily_price_val

    if daily_price_val <= 0:
        daily_price_text = "On request"
    elif pricing_currency == "USD":
        daily_price_text = f"USD {int(round(daily_price_val)):,}"
    else:
        daily_price_text = f"Rp {int(round(daily_price_val)):,}".replace(",", ".")

    raw_name = product.get("name") or transport.get("model") or "Rental Unit"
    name = raw_name if raw_name.lower().endswith("or similar") else f"{raw_name} or Similar"
    exterior = transport.get("exterior_photo_url")
    interior = transport.get("interior_photo_url")
    cover = product.get("cover_url") or exterior or interior or tier.get("cover_url")
    gallery_urls = _gallery_urls(product)

    example_models = transport.get("example_models") or product.get("example_models") or []
    fleet_quantity = transport.get("fleet_quantity") or product.get("fleet_quantity") or 1

    return {
        "name": name,
        "slug": product.get("slug"),
        "detail_url": f"/transportation/rental/{product.get('slug')}" if product.get("slug") else "/transportation/rental",
        "description": product.get("description") or "Reliable rental unit for flexible Bali travel.",
        "unit_type": transport.get("unit_type") or tier.get("label") or "Rental Car",
        "tier_id": tier_id,
        "tier_label": tier.get("label") or _label(tier_id, "Tier"),
        "brand": transport.get("brand") or "",
        "model": transport.get("model") or "",
        "example_models": example_models,
        "fleet_quantity": fleet_quantity,
        "is_group_booking": True,
        "cover_url": _image_url(cover),
        "exterior_photo_url": _image_url(exterior or cover),
        "interior_photo_url": _image_url(interior or cover),
        "gallery_1_url": gallery_urls[0] if len(gallery_urls) > 0 else "",
        "gallery_2_url": gallery_urls[1] if len(gallery_urls) > 1 else "",
        "gallery_urls": gallery_urls,
        "daily_price": daily_price,
        "daily_price_currency": pricing_currency,
        "daily_price_idr": daily_price_idr,
        "daily_price_text": daily_price_text,
        "min_days": min_days,
        "deposit_amount": deposit_amount,
        "delivery_fee": delivery_fee,
        "transmission": _label(rental.get("transmission"), "Automatic"),
        "fuel": _label(rental.get("fuel"), "Petrol"),
        "rental_type": "Self Drive",
        "passenger_capacity": specs.get("passenger_capacity") or 0,
        "luggage_capacity": specs.get("luggage_capacity") or 0,
        "documents_required": rental.get("documents_required") or ["International Driving Permit (SIM International)", "Passport"],
        "terms": rental.get("terms") or ["Price excludes fuel", "Self Drive (Lepas Kunci) rental", "Refundable Security Deposit: $100"],
        "is_available_on_request": rental.get("is_available_on_request", True),
        "amenities": product.get("amenities") or [],
        "whatsapp_url": _availability_url(name),
    }


async def _rental_product(slug: str) -> dict | None:
    return await get_collection("products").find_one(
        {
            "slug": slug,
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        }
    )


def _unit_is_rentable(product: dict) -> tuple[bool, str]:
    rental = product.get("rental") or {}
    unit_status = str(rental.get("unit_status") or product.get("unit_status") or "available").strip().lower()
    if unit_status not in {"available", ""}:
        return False, f"This vehicle group is currently {unit_status.replace('_', ' ')}."
    return True, ""


@router.get("/transportation/rental", response_class=HTMLResponse, tags=["Transportation"])
async def rental_page(request: Request):
    docs = await get_collection("products").find(
        {
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        }
    ).sort("name", 1).to_list(length=100)

    tiers = await get_collection("master_tiers").find({}).to_list(length=100)
    tier_by_id = {tier.get("id"): tier for tier in tiers if tier.get("id")}

    rental_units = [_rental_unit(doc, tier_by_id) for doc in docs]
    featured_unit = rental_units[0] if rental_units else None

    now_bali = datetime.now(timezone(timedelta(hours=8)))
    default_pickup_date = (now_bali + timedelta(days=1)).strftime("%Y-%m-%d")
    default_return_date = (now_bali + timedelta(days=2)).strftime("%Y-%m-%d")

    return templates.TemplateResponse(
        "public/rental.html",
        {
            "request": request,
            "title": "Car Rental in Bali | Bro Dewata",
            "description": "Browse Bro Dewata rental units in Bali, compare vehicle features, and check availability via WhatsApp.",
            "rental_units": rental_units,
            "featured_unit": featured_unit,
            "default_pickup_date": default_pickup_date,
            "default_return_date": default_return_date,
            "whatsapp_number": _whatsapp_number(),
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        },
    )


def _unit_images(unit: dict) -> list[str]:
    images: list[str] = []
    for value in [unit.get("cover_url"), unit.get("exterior_photo_url"), unit.get("interior_photo_url"), *(unit.get("gallery_urls") or [])]:
        if value and value not in images:
            images.append(value)
    return images or [_image_url(None)]


@router.get("/api/rental/{slug}/availability", tags=["Transportation"])
async def rental_availability_api(request: Request, slug: str):
    doc = await _rental_product(slug)
    if not doc:
        return JSONResponse({"ok": False, "message": "Rental unit not found."}, status_code=404)

    fleet_quantity = (doc.get("transport") or {}).get("fleet_quantity") or doc.get("fleet_quantity") or 1
    start = request.query_params.get("start") or request.query_params.get("start_date")
    end = request.query_params.get("end") or request.query_params.get("end_date")
    if not start or not end:
        return JSONResponse({"ok": False, "message": "start and end query parameters are required."}, status_code=400)

    try:
        period = parse_rental_period(start_date=start, end_date=end)
        requested_dates = rental_blocked_dates(period, include_return_day=RENTAL_INCLUDE_RETURN_DAY)
        unavailable = await calendar_unavailable_dates(slug, period.start_date, period.end_date, fleet_quantity=fleet_quantity)
    except RentalAvailabilityError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)

    return JSONResponse({"ok": True, "unit_slug": slug, "requested_dates": requested_dates, "unavailable_dates": unavailable, "available": not any(date_value in set(unavailable) for date_value in requested_dates), "include_return_day": RENTAL_INCLUDE_RETURN_DAY})


@router.get("/transportation/rental/{slug}", response_class=HTMLResponse, tags=["Transportation"])
async def rental_detail_page(request: Request, slug: str):
    doc = await _rental_product(slug)
    if not doc:
        raise HTTPException(status_code=404, detail="Rental unit not found.")

    tiers = await get_collection("master_tiers").find({}).to_list(length=100)
    tier_by_id = {tier.get("id"): tier for tier in tiers if tier.get("id")}
    unit = _rental_unit(doc, tier_by_id)
    images = _unit_images(unit)

    return templates.TemplateResponse("public/rental_detail.html", {"request": request, "title": f"{unit.get('name')} Rental | Bro Dewata", "description": unit.get("description") or "Bro Dewata rental unit detail.", "unit": unit, "images": images, "whatsapp_number": _whatsapp_number()})


@router.get("/transportation/rental/{slug}/book", response_class=HTMLResponse, tags=["Transportation"])
async def rental_booking_page(request: Request, slug: str):
    customer_user = get_current_customer_user(request)
    profile = await load_customer_profile(customer_user)

    doc = await _rental_product(slug)
    if not doc:
        raise HTTPException(status_code=404, detail="Rental unit not found.")

    tiers = await get_collection("master_tiers").find({}).to_list(length=100)
    tier_by_id = {tier.get("id"): tier for tier in tiers if tier.get("id")}
    unit = _rental_unit(doc, tier_by_id)
    images = _unit_images(unit)

    now_bali = datetime.now(timezone(timedelta(hours=8)))
    default_pickup_date = (now_bali + timedelta(days=1)).strftime("%Y-%m-%d")
    default_return_date = (now_bali + timedelta(days=2)).strftime("%Y-%m-%d")

    return templates.TemplateResponse("public/rental_booking.html", {"request": request, "title": f"Book {unit.get('name')} | Bro Dewata", "description": f"Book your {unit.get('name')} rental in Bali online.", "unit": unit, "images": images, "default_pickup_date": default_pickup_date, "default_return_date": default_return_date, "whatsapp_number": _whatsapp_number(), "customer_user": customer_user, "customer_profile": profile, "customer_prefill": customer_prefill(customer_user, profile), "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY})


@router.post("/transportation/rental/{slug}/book", tags=["Transportation"])
async def create_rental_booking(request: Request, slug: str):
    customer_user = get_current_customer_user_api(request)
    profile = await load_customer_profile(customer_user)
    prefill = customer_prefill(customer_user, profile)

    doc = await _rental_product(slug)
    if not doc:
        return JSONResponse({"ok": False, "message": "Rental unit not found."}, status_code=404)

    rentable, unavailable_reason = _unit_is_rentable(doc)
    if not rentable:
        return JSONResponse({"ok": False, "message": unavailable_reason}, status_code=409)

    tiers = await get_collection("master_tiers").find({}).to_list(length=100)
    tier_by_id = {tier.get("id"): tier for tier in tiers if tier.get("id")}
    unit = _rental_unit(doc, tier_by_id)
    fleet_quantity = (doc.get("transport") or {}).get("fleet_quantity") or doc.get("fleet_quantity") or 1

    payload = await request.json()
    customer = apply_customer_prefill({"full_name": str(payload.get("full_name") or "").strip(), "whatsapp": str(payload.get("whatsapp") or "").strip(), "email": str(payload.get("email") or "").strip(), "country": str(payload.get("country") or "").strip()}, prefill)

    name = customer.get("full_name", "")
    whatsapp = customer.get("whatsapp", "")
    country = customer.get("country", "")
    rental_type = "Self Drive"
    start_date = str(payload.get("start_date") or "").strip()
    start_time = str(payload.get("start_time") or "09:00").strip()
    end_date = str(payload.get("end_date") or "").strip()
    end_time = str(payload.get("end_time") or "09:00").strip()
    pickup_location = str(payload.get("pickup_location") or "").strip()
    dropoff_location = str(payload.get("dropoff_location") or "").strip()
    is_different_return = bool(payload.get("is_different_return")) or (dropoff_location and dropoff_location != pickup_location)
    flight_airline = str(payload.get("flight_airline") or "").strip()
    flight_number = str(payload.get("flight_number") or "").strip()
    flight_info = {}
    if flight_number:
        from app.services.aviationstack_service import lookup_flight
        flight_info = await lookup_flight(flight_number, start_date)
        if flight_info.get("airline") and not flight_airline:
            flight_airline = flight_info["airline"]
    notes = str(payload.get("notes") or "").strip()
    
    # Avis Flow: Add-ons & Payment Choice
    selected_add_ons = payload.get("add_ons") or []
    payment_option = str(payload.get("payment_option") or "pay_now").strip().lower()

    if not name or not whatsapp or not start_date or not end_date:
        return JSONResponse({"ok": False, "message": "Required fields are missing."}, status_code=400)

    try:
        period = parse_rental_period(start_date=start_date, end_date=end_date, start_time=start_time, end_time=end_time)

        pickup_match = await match_delivery_zone(pickup_location)
        dropoff_match = await match_delivery_zone(dropoff_location) if dropoff_location else pickup_match
        zone_fee = max(pickup_match["delivery_fee"], dropoff_match["delivery_fee"])
        zone_min_days = max(pickup_match["minimum_rental_days"], dropoff_match["minimum_rental_days"])

        pricing = calculate_rental_pricing(
            unit,
            period,
            policy=RentalPricingPolicy(include_return_day=RENTAL_INCLUDE_RETURN_DAY, deposit_payable_online=False),
            selected_add_ons=selected_add_ons,
            payment_option=payment_option,
            is_different_return=is_different_return,
            delivery_fee=zone_fee,
            override_min_days=zone_min_days,
        )
        item_details = rental_payment_item_details(unit, pricing)
        blocked_dates = rental_blocked_dates(period, include_return_day=RENTAL_INCLUDE_RETURN_DAY)
        lock_result = await hold_unit_dates(unit_slug=slug, unit_name=unit.get("name") or slug, dates=blocked_dates, fleet_quantity=fleet_quantity, customer_uid=customer_user.get("sub"), source="public_rental", metadata={"rental_type": rental_type, "payment_required": True})
    except RentalPricingError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=422)
    except RentalAvailabilityConflict as exc:
        return JSONResponse({"ok": False, "message": str(exc), "conflicting_dates": exc.conflicting_dates}, status_code=409)
    except RentalAvailabilityError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)

    full_notes_lines = [
        f"Rental Option: {rental_type}",
        f"Payment Option: {'Pay Now (Online Discount 5% OFF)' if payment_option == 'pay_now' else 'Pay at Delivery / Counter'}",
        f"Period: {start_date} ({start_time}) to {end_date} ({end_time})",
        f"Pickup: {pickup_location}",
        f"Drop-off: {dropoff_location}",
    ]
    if flight_airline or flight_number:
        full_notes_lines.append(f"Flight Info: {flight_airline} {flight_number}".strip())
    if country:
        full_notes_lines.append(f"Nationality: {country}")
    if pricing.get("add_ons_breakdown"):
        addon_names = ", ".join(item["name"] for item in pricing["add_ons_breakdown"])
        full_notes_lines.append(f"Selected Add-ons: {addon_names}")
    if notes:
        full_notes_lines.append(f"Customer Notes: {notes}")

    formatted_notes = "\n".join(full_notes_lines)

    now_utc = datetime.now(timezone.utc)
    inserted_id = ObjectId()
    booking_code = f"BD-RENT-{now_utc.strftime('%Y%m%d')}-{str(inserted_id)[-6:].upper()}"
    payment_method_url = f"/bookings/{inserted_id}/payment-method"
    unit_cover = unit.get("cover_url") or unit.get("exterior_photo_url") or unit.get("interior_photo_url")

    booking_doc = {
        "_id": inserted_id,
        "booking_code": booking_code,
        "booking_type": "product",
        "service_type": "rental",
        "module": "rental",
        "status": "pending_payment" if payment_option == "pay_now" else "confirmed",
        "payment_status": "unpaid",
        **customer_snapshot(customer_user, customer, prefill),
        "product_slug": slug,
        "product_name": unit.get("name"),
        "cover_url": unit_cover,
        "vendor_slug": unit.get("vendor_slug") or doc.get("vendor_slug"),
        "vendor_name": unit.get("vendor_name"),
        "travel_date": start_date,
        "pickup_location": pickup_location,
        "dropoff_location": dropoff_location,
        "guest_count": unit.get("passenger_capacity") or 1,
        "request_details": {"service_type": "rental", "date": start_date, "time": start_time, "return_date": end_date, "return_time": end_time, "pickup_name": pickup_location, "destination_name": dropoff_location, "adults": unit.get("passenger_capacity") or 1, "luggage": unit.get("luggage_capacity") or 0},
        "route": {"pickup": {"name": pickup_location}, "destination": {"name": dropoff_location}},
        "selected_vehicle": {"label": unit.get("name"), "name": unit.get("name"), "slug": slug, "cover_url": unit_cover, "image": unit_cover, "passenger_capacity": unit.get("passenger_capacity"), "luggage_capacity": unit.get("luggage_capacity")},
        "notes": formatted_notes,
        "source": "public_rental",
        "pricing": pricing,
        "payment_item_details": item_details,
        "payment_method_url": payment_method_url,
        "payment_status_url": payment_method_url,
        "payment": {"status": "unpaid", "gross_amount": pricing.get("payable_amount"), "currency": pricing.get("currency") or "USD", "payment_method_url": payment_method_url},
        "availability": lock_payload_for_booking(lock_result, period, include_return_day=RENTAL_INCLUDE_RETURN_DAY),
        "created_at": now_utc,
        "updated_at": now_utc,
        "status_history": [{"status": "pending_payment" if payment_option == "pay_now" else "confirmed", "at": now_utc, "by": "system", "note": "Rental booking submitted online, unit dates held"}],
        "rental_details": {
            "rental_type": rental_type,
            "start_date": start_date,
            "start_time": start_time,
            "end_date": end_date,
            "end_time": end_time,
            "pickup_location": pickup_location,
            "dropoff_location": dropoff_location,
            "flight_airline": flight_airline,
            "flight_number": flight_number,
            "flight_info": flight_info,
            "payment_option": payment_option,
            "add_ons": pricing.get("add_ons_breakdown") or [],
        },
    }

    try:
        await get_collection("bookings").insert_one(booking_doc)
        await attach_locks_to_booking(request_id=lock_result.get("request_id"), booking_id=inserted_id, booking_code=booking_code)
    except Exception:
        await release_request_locks(lock_result.get("request_id"), reason="booking_create_failed")
        raise

    return JSONResponse({"ok": True, "booking_id": str(inserted_id), "booking_code": booking_code, "status": booking_doc["status"], "payment_status": "unpaid", "payment_method_url": payment_method_url, "payment_status_url": payment_method_url, "availability": booking_doc.get("availability"), "pricing": pricing, "message": "Your rental booking has been reserved successfully."})


@router.get("/transportation/rental/manage-booking", response_class=HTMLResponse, tags=["Transportation"])
async def rental_manage_booking_page(request: Request):
    return templates.TemplateResponse(
        "public/rental_manage_booking.html",
        {
            "request": request,
            "title": "Manage Rental Booking | Bro Dewata",
            "description": "View, modify, or check your Bro Dewata car rental booking status online.",
            "whatsapp_number": _whatsapp_number(),
        },
    )


@router.post("/transportation/rental/manage-booking/search", tags=["Transportation"])
async def rental_manage_booking_search(request: Request):
    payload = await request.json()
    booking_code = str(payload.get("booking_code") or "").strip().upper()
    email_or_phone = str(payload.get("email_or_phone") or "").strip().lower()

    if not booking_code or not email_or_phone:
        return JSONResponse({"ok": False, "message": "Booking code and email/phone are required."}, status_code=400)

    bookings_col = get_collection("bookings")
    query = {
        "booking_code": booking_code,
        "$or": [
            {"customer_email": {"$regex": f"^{email_or_phone}$", "$options": "i"}},
            {"customer_phone": {"$regex": f"{email_or_phone}", "$options": "i"}},
            {"whatsapp": {"$regex": f"{email_or_phone}", "$options": "i"}},
        ],
    }
    booking = await bookings_col.find_one(query)
    if not booking:
        return JSONResponse({"ok": False, "message": "No reservation found matching the booking code and contact provided."}, status_code=404)

    return JSONResponse(
        {
            "ok": True,
            "booking": {
                "booking_code": booking.get("booking_code"),
                "status": booking.get("status"),
                "payment_status": booking.get("payment_status"),
                "customer_name": booking.get("customer_name"),
                "product_name": booking.get("product_name"),
                "travel_date": booking.get("travel_date"),
                "pickup_location": booking.get("pickup_location"),
                "dropoff_location": booking.get("dropoff_location"),
                "rental_details": booking.get("rental_details") or {},
                "pricing": booking.get("pricing") or {},
                "created_at": booking.get("created_at").isoformat() if isinstance(booking.get("created_at"), datetime) else str(booking.get("created_at")),
            },
        }
    )