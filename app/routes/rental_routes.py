from urllib.parse import quote

from datetime import datetime, timezone
from bson import ObjectId
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.core.user_session import get_current_customer_user, get_current_customer_user_api
from app.routes import admin_products

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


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
        return f"IDR {int(round(amount)):,}"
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
    deposit_amount = tier_rental_pricing.get("deposit_amount") or product_rental_pricing.get("deposit_amount") or 0
    delivery_fee = tier_rental_pricing.get("delivery_fee") or product_rental_pricing.get("delivery_fee") or 0

    name = product.get("name") or transport.get("model") or "Rental Unit"
    exterior = transport.get("exterior_photo_url")
    interior = transport.get("interior_photo_url")
    cover = product.get("cover_url") or exterior or interior or tier.get("cover_url")
    gallery_urls = _gallery_urls(product)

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
        "cover_url": _image_url(cover),
        "exterior_photo_url": _image_url(exterior or cover),
        "interior_photo_url": _image_url(interior or cover),
        "gallery_1_url": gallery_urls[0] if len(gallery_urls) > 0 else "",
        "gallery_2_url": gallery_urls[1] if len(gallery_urls) > 1 else "",
        "gallery_urls": gallery_urls,
        "daily_price": daily_price,
        "daily_price_text": _money(daily_price),
        "min_days": min_days,
        "deposit_amount": deposit_amount,
        "delivery_fee": delivery_fee,
        "transmission": _label(rental.get("transmission"), "On request"),
        "fuel": _label(rental.get("fuel"), "On request"),
        "rental_type": _label(rental.get("rental_type"), "Self Drive"),
        "passenger_capacity": specs.get("passenger_capacity") or 0,
        "luggage_capacity": specs.get("luggage_capacity") or 0,
        "documents_required": rental.get("documents_required") or ["SIM A", "KTP / Passport"],
        "terms": rental.get("terms") or ["Price excludes fuel", "Unit availability will be confirmed via WhatsApp"],
        "is_available_on_request": rental.get("is_available_on_request", True),
        "amenities": product.get("amenities") or [],
        "whatsapp_url": _availability_url(name),
    }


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

    return templates.TemplateResponse(
        "public/rental.html",
        {
            "request": request,
            "title": "Car Rental in Bali | Bro Dewata",
            "description": "Browse Bro Dewata rental units in Bali, compare vehicle features, and check availability via WhatsApp.",
            "rental_units": rental_units,
            "featured_unit": featured_unit,
            "whatsapp_number": _whatsapp_number(),
        },
    )


def _unit_images(unit: dict) -> list[str]:
    images: list[str] = []
    for value in [
        unit.get("cover_url"),
        unit.get("exterior_photo_url"),
        unit.get("interior_photo_url"),
        *(unit.get("gallery_urls") or []),
    ]:
        if value and value not in images:
            images.append(value)
    return images or [_image_url(None)]


async def _load_customer_profile(customer_user: dict) -> dict:
    sub = str(customer_user.get("sub") or "").strip()
    email = str(customer_user.get("email") or "").strip().lower()
    ors: list[dict] = []
    if sub:
        ors.extend([
            {"firebase_uid": sub},
            {"google_sub": sub},
            {"auth_providers.google.sub": sub},
        ])
    if email:
        ors.append({"email": email})
    if not ors:
        return {}
    try:
        return await get_collection("users").find_one({"$or": ors}) or {}
    except Exception:
        return {}


@router.get("/transportation/rental/{slug}", response_class=HTMLResponse, tags=["Transportation"])
async def rental_detail_page(request: Request, slug: str):
    doc = await get_collection("products").find_one(
        {
            "slug": slug,
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        }
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Rental unit not found.")

    tiers = await get_collection("master_tiers").find({}).to_list(length=100)
    tier_by_id = {tier.get("id"): tier for tier in tiers if tier.get("id")}
    unit = _rental_unit(doc, tier_by_id)
    images = _unit_images(unit)

    return templates.TemplateResponse(
        "public/rental_detail.html",
        {
            "request": request,
            "title": f"{unit.get('name')} Rental | Bro Dewata",
            "description": unit.get("description") or "Bro Dewata rental unit detail.",
            "unit": unit,
            "images": images,
            "whatsapp_number": _whatsapp_number(),
        },
    )


@router.get("/transportation/rental/{slug}/book", response_class=HTMLResponse, tags=["Transportation"])
async def rental_booking_page(request: Request, slug: str):
    customer_user = get_current_customer_user(request)
    customer_profile = await _load_customer_profile(customer_user)

    doc = await get_collection("products").find_one(
        {
            "slug": slug,
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        }
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Rental unit not found.")

    tiers = await get_collection("master_tiers").find({}).to_list(length=100)
    tier_by_id = {tier.get("id"): tier for tier in tiers if tier.get("id")}
    unit = _rental_unit(doc, tier_by_id)
    images = _unit_images(unit)

    return templates.TemplateResponse(
        "public/rental_booking.html",
        {
            "request": request,
            "title": f"Book {unit.get('name')} | Bro Dewata",
            "description": f"Book your {unit.get('name')} rental in Bali online.",
            "unit": unit,
            "images": images,
            "whatsapp_number": _whatsapp_number(),
            "customer_user": customer_user,
            "customer_profile": customer_profile,
        },
    )


@router.post("/transportation/rental/{slug}/book", tags=["Transportation"])
async def create_rental_booking(request: Request, slug: str):
    customer_user = get_current_customer_user_api(request)
    customer_profile = await _load_customer_profile(customer_user)

    doc = await get_collection("products").find_one(
        {
            "slug": slug,
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        }
    )
    if not doc:
        return JSONResponse({"ok": False, "message": "Rental unit not found."}, status_code=404)

    tiers = await get_collection("master_tiers").find({}).to_list(length=100)
    tier_by_id = {tier.get("id"): tier for tier in tiers if tier.get("id")}
    unit = _rental_unit(doc, tier_by_id)

    payload = await request.json()

    session_name = str(customer_profile.get("full_name") or customer_user.get("name") or "").strip()
    session_email = str(customer_profile.get("email") or customer_user.get("email") or "").strip()
    session_whatsapp = str(customer_profile.get("whatsapp") or customer_profile.get("phone") or "").strip()

    name = payload.get("full_name", "").strip() or session_name
    whatsapp = payload.get("whatsapp", "").strip() or session_whatsapp
    email = payload.get("email", "").strip() or session_email
    country = payload.get("country", "").strip()
    rental_type = payload.get("rental_type", "Self Drive").strip()
    start_date = payload.get("start_date", "").strip()
    start_time = payload.get("start_time", "").strip()
    end_date = payload.get("end_date", "").strip()
    end_time = payload.get("end_time", "").strip()
    pickup_location = payload.get("pickup_location", "").strip()
    dropoff_location = payload.get("dropoff_location", "").strip()
    flight_number = payload.get("flight_number", "").strip()
    notes = payload.get("notes", "").strip()

    if not name or not whatsapp or not start_date or not end_date:
        return JSONResponse({"ok": False, "message": "Required fields are missing."}, status_code=400)

    # Format notes to include rental details so it's readable in the standard admin UI
    full_notes_lines = [
        f"Rental Option: {rental_type}",
        f"Period: {start_date} ({start_time}) to {end_date} ({end_time})",
        f"Pickup: {pickup_location}",
        f"Drop-off: {dropoff_location}"
    ]
    if flight_number:
        full_notes_lines.append(f"Flight Number: {flight_number}")
    if country:
        full_notes_lines.append(f"Nationality: {country}")
    if notes:
        full_notes_lines.append(f"Customer Notes: {notes}")

    formatted_notes = "\n".join(full_notes_lines)

    now_utc = datetime.now(timezone.utc)
    booking_doc = {
        "booking_type": "product",
        "status": "new",
        "customer_uid": customer_user.get("sub"),
        "customer_name": name,
        "customer_email": email if email else None,
        "customer_whatsapp": whatsapp,
        "customer": {
            "uid": customer_user.get("sub"),
            "full_name": name,
            "email": email if email else None,
            "whatsapp": whatsapp,
        },
        "product_slug": slug,
        "product_name": unit.get("name"),
        "vendor_slug": unit.get("vendor_slug") or doc.get("vendor_slug"),
        "vendor_name": unit.get("vendor_name"),
        "travel_date": start_date,
        "pickup_location": pickup_location,
        "dropoff_location": dropoff_location,
        "guest_count": unit.get("passenger_capacity") or 1,
        "notes": formatted_notes,
        "source": "public_rental",
        "created_at": now_utc,
        "updated_at": now_utc,
        "status_history": [
            {
                "status": "new",
                "at": now_utc,
                "by": "system",
                "note": "Rental booking submitted online"
            }
        ],
        "rental_details": {
            "rental_type": rental_type,
            "start_date": start_date,
            "start_time": start_time,
            "end_date": end_date,
            "end_time": end_time,
            "flight_number": flight_number
        }
    }

    collection = get_collection("bookings")
    inserted_id = ObjectId()
    booking_code = f"BD-{now_utc.strftime('%Y%m%d')}-{str(inserted_id)[-6:].upper()}"
    
    booking_doc["_id"] = inserted_id
    booking_doc["booking_code"] = booking_code

    await collection.insert_one(booking_doc)

    return JSONResponse({
        "ok": True,
        "booking_code": booking_code,
        "message": "Your rental booking has been successfully submitted! Admin will contact you on WhatsApp."
    })