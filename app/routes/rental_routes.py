from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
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
