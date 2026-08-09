from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

from bson import ObjectId
from fastapi import Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_products
from app.services.handover_otp_service import generate_ride_otp, verify_ride_otp
from app.services.r2_storage_service import R2StorageError, r2_is_configured, upload_rental_unit_image, upload_rental_unit_images

router = admin_products.router

templates = Jinja2Templates(directory="app/templates")

UNIT_STATUSES = ["available", "booked", "maintenance", "inactive"]
RENTAL_TYPES = ["self_drive"]
TRANSMISSIONS = ["automatic", "manual"]
FUELS = ["petrol", "diesel", "hybrid", "electric"]
UNIT_TYPES = ["city_car", "mpv", "suv", "luxury", "van", "scooter", "motorcycle", "other"]
BOOKING_STATUSES = ["pending_payment", "confirmed", "awaiting_handover", "rental_active", "return_pending", "completed", "cancelled"]
DEFAULT_DOCUMENTS_REQUIRED = ["International Driving Permit (SIM International)", "Passport"]
DEFAULT_RENTAL_TERMS = ["Price excludes fuel", "Self Drive (Lepas Kunci) rental", "Refundable Security Deposit: $100"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _slugify(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-") or "rental-unit"


def _to_int(value: Any, default: int | None = None) -> int | None:
    try:
        if value in (None, ""):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _to_float(value: Any, default: float = 0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _split_lines(value: Any) -> list[str]:
    return [line.strip() for line in str(value or "").splitlines() if line.strip()]


def _money(value: Any) -> str:
    amount = _to_float(value, 0)
    if amount <= 0:
        return "-"
    return f"USD {int(round(amount)):,}"


def _normal_status(value: Any) -> str:
    value = str(value or "available").strip().lower()
    return value if value in UNIT_STATUSES else "available"


def _normal_choice(value: Any, options: list[str], default: str) -> str:
    value = str(value or default).strip().lower()
    return value if value in options else default


def _serialize(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _serialize(item) for key, item in value.items()}
    return value


def _image_url(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("url")
    if not value:
        return ""
    value = str(value).strip()
    if value.startswith(("http://", "https://", "/")):
        return value
    return f"/{value}"


def _url_from_item(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("url")
    value = _clean(value)
    return value


def _dedupe_urls(values: list[Any]) -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for item in values:
        url = _url_from_item(item)
        if not url or url in seen:
            continue
        urls.append(url)
        seen.add(url)
    return urls


def _rental_unit_query() -> dict[str, Any]:
    return {
        "$or": [
            {"category_id": "transport", "service_types": "rental"},
            {"service_types": "rental"},
            {"category": "car_rental"},
            {"category_id": "car_rental"},
        ]
    }


def _unit_status_query(status: str) -> dict[str, Any]:
    normal_status = _normal_status(status)
    return {"$or": [{"rental.unit_status": normal_status}, {"unit_status": normal_status}]}


def _doc_id_query(value: str) -> dict[str, Any]:
    value = str(value or "").strip()
    if ObjectId.is_valid(value):
        return {"_id": ObjectId(value)}
    return {"booking_code": value}


async def _next_slug(collection, value: str, current: str | None = None) -> str:
    base = _slugify(value)
    candidate = base
    counter = 2
    while True:
        found = await collection.find_one({"slug": candidate})
        if not found or (current and found.get("slug") == current):
            return candidate
        candidate = f"{base}-{counter}"
        counter += 1


async def _load_vendors() -> list[dict[str, Any]]:
    docs = await get_collection("vendors").find({}).sort("name", 1).to_list(length=500)
    return [
        {
            "_id": str(doc.get("_id")),
            "slug": doc.get("slug"),
            "name": doc.get("name") or doc.get("slug"),
        }
        for doc in docs
    ]


def _vendor_by_slug(vendors: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {vendor.get("slug"): vendor for vendor in vendors if vendor.get("slug")}


def _prepare_unit(doc: dict[str, Any], vendors_by_slug: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    item = _serialize(doc)
    transport = item.get("transport") or {}
    specs = transport.get("specifications") or item.get("specifications") or {}
    rental = item.get("rental") or {}
    pricing = item.get("pricing") or {}
    rental_pricing = pricing.get("rental") or {}
    vendor = (vendors_by_slug or {}).get(item.get("vendor_slug")) or {}
    media = item.get("media") or {}
    cover_url = item.get("cover_url") or transport.get("exterior_photo_url") or transport.get("interior_photo_url")
    images = _dedupe_urls(item.get("images") or [])
    rental_images = []
    for image in media.get("rental_images") or []:
        if isinstance(image, dict):
            normalized_image = dict(image)
        else:
            normalized_image = {"url": image}
        if normalized_image.get("url"):
            rental_images.append(normalized_image)

    item.update(
        {
            "cover_src": _image_url(cover_url),
            "cover_url": cover_url,
            "brand": item.get("brand") or transport.get("brand"),
            "model": item.get("model") or transport.get("model"),
            "year": item.get("year") or transport.get("year"),
            "plate_number": item.get("plate_number") or transport.get("plate_number"),
            "example_models": transport.get("example_models") or item.get("example_models") or [],
            "example_models_text": "\n".join(transport.get("example_models") or item.get("example_models") or []),
            "fleet_quantity": transport.get("fleet_quantity") or item.get("fleet_quantity") or 1,
            "is_group_booking": True,
            "unit_type": rental.get("unit_type") or transport.get("unit_type") or "other",
            "rental_type": "self_drive",
            "transmission": rental.get("transmission") or transport.get("transmission") or "automatic",
            "fuel": rental.get("fuel") or transport.get("fuel") or "petrol",
            "passenger_capacity": specs.get("passenger_capacity") or specs.get("passengers") or item.get("passengers"),
            "luggage_capacity": specs.get("luggage_capacity") or specs.get("luggage") or item.get("luggage"),
            "daily_price": rental_pricing.get("daily_price") or 0,
            "daily_price_text": _money(rental_pricing.get("daily_price")),
            "deposit_amount": rental_pricing.get("deposit_amount") or 0,
            "deposit_amount_text": _money(rental_pricing.get("deposit_amount")),
            "delivery_fee": rental_pricing.get("delivery_fee") or 0,
            "delivery_fee_text": _money(rental_pricing.get("delivery_fee")),
            "min_days": rental_pricing.get("min_days") or 1,
            "documents_text": "\n".join(rental.get("documents_required") or DEFAULT_DOCUMENTS_REQUIRED),
            "terms_text": "\n".join(rental.get("terms") or DEFAULT_RENTAL_TERMS),
            "unit_status": _normal_status(rental.get("unit_status") or item.get("unit_status")),
            "vendor_name": item.get("vendor_name") or vendor.get("name") or item.get("vendor_slug") or "Bro Dewata",
            "exterior_photo_url": transport.get("exterior_photo_url"),
            "interior_photo_url": transport.get("interior_photo_url"),
            "exterior_photo_src": _image_url(transport.get("exterior_photo_url")),
            "interior_photo_src": _image_url(transport.get("interior_photo_url")),
            "images": images,
            "rental_images": rental_images,
            "image_count": len(images),
            "internal_notes": item.get("internal_notes") or "",
            "is_insurance_included": bool(item.get("is_insurance_included") if item.get("is_insurance_included") is not None else rental.get("is_insurance_included", False)),
            "insurance_daily_fee": _to_float(item.get("insurance_daily_fee") if item.get("insurance_daily_fee") is not None else rental.get("insurance_daily_fee"), 0),
            "insurance_coverage_notes": item.get("insurance_coverage_notes") or rental.get("insurance_coverage_notes") or "",
        }
    )
    return item


def _context(request: Request, admin: dict, **extra: Any) -> dict[str, Any]:
    return {
        "request": request,
        "admin": admin,
        "unit_statuses": UNIT_STATUSES,
        "rental_types": RENTAL_TYPES,
        "transmissions": TRANSMISSIONS,
        "fuels": FUELS,
        "unit_types": UNIT_TYPES,
        "booking_statuses": BOOKING_STATUSES,
        "r2_configured": r2_is_configured(),
        **extra,
    }


async def _rental_unit_slugs() -> list[str]:
    docs = await get_collection("products").find(_rental_unit_query(), {"slug": 1}).to_list(length=1000)
    return [str(doc.get("slug")) for doc in docs if doc.get("slug")]


async def _rental_booking_base_query() -> dict[str, Any]:
    slugs = await _rental_unit_slugs()
    ors: list[dict[str, Any]] = [
        {"service_type": "rental"},
        {"booking_type": "rental"},
        {"rental": {"$exists": True}},
        {"fulfillment.type": "rental_handover"},
    ]
    if slugs:
        ors.extend(
            [
                {"product_slug": {"$in": slugs}},
                {"unit_slug": {"$in": slugs}},
                {"rental.unit_slug": {"$in": slugs}},
            ]
        )
    return {"$or": ors}


def _customer_name(booking: dict[str, Any]) -> str:
    customer = booking.get("customer") or {}
    return (
        customer.get("full_name")
        or customer.get("name")
        or booking.get("customer_name")
        or booking.get("name")
        or "Guest"
    )


def _customer_contact(booking: dict[str, Any]) -> str:
    customer = booking.get("customer") or {}
    return customer.get("whatsapp") or customer.get("phone") or customer.get("email") or booking.get("customer_whatsapp") or booking.get("phone") or "-"


def _unit_name_from_booking(booking: dict[str, Any]) -> str:
    rental = booking.get("rental") or {}
    selected_vehicle = booking.get("selected_vehicle") or {}
    return (
        rental.get("unit_name")
        or selected_vehicle.get("label")
        or selected_vehicle.get("name")
        or booking.get("product_name")
        or booking.get("item_name")
        or "Rental Unit"
    )


def _prepare_booking(doc: dict[str, Any]) -> dict[str, Any]:
    item = _serialize(doc)
    request_details = item.get("request_details") or {}
    rental = item.get("rental") or {}
    pricing = item.get("pricing") or {}
    payment = item.get("payment") or {}
    fulfillment = item.get("fulfillment") or {}
    handover_otp = fulfillment.get("handover_otp") or {}

    item.update(
        {
            "customer_name": _customer_name(item),
            "customer_contact": _customer_contact(item),
            "unit_name": _unit_name_from_booking(item),
            "rental_start": rental.get("start_date") or request_details.get("date") or item.get("travel_date") or "-",
            "rental_end": rental.get("end_date") or request_details.get("return_date") or "-",
            "pickup_location": rental.get("pickup_location") or request_details.get("pickup_name") or item.get("pickup_location") or "-",
            "total_text": _money(pricing.get("total_estimate") or pricing.get("total") or payment.get("gross_amount")),
            "deposit_text": _money(rental.get("deposit_amount") or (pricing.get("rental") or {}).get("deposit_amount")),
            "booking_status": item.get("status") or item.get("booking_status") or "-",
            "handover_status": fulfillment.get("status") or "not_started",
            "otp_attempt_count": handover_otp.get("attempt_count") or 0,
            "payment_status_info": item.get("payment_status") or payment.get("status") or "-",
        }
    )
    return item


async def _build_unit_doc(existing: dict[str, Any] | None, form: dict[str, Any], files: dict[str, Any]) -> tuple[dict[str, Any], str]:
    products = get_collection("products")
    current_slug = existing.get("slug") if existing else None
    final_slug = _slugify(form.get("slug") or form.get("name"))
    if not existing or final_slug != current_slug:
        final_slug = await _next_slug(products, final_slug, current_slug)

    vendors = await _load_vendors()
    vendor = _vendor_by_slug(vendors).get(_clean(form.get("vendor_slug")) or "") or {}
    existing_transport = (existing or {}).get("transport") or {}
    existing_rental = (existing or {}).get("rental") or {}
    existing_pricing = (existing or {}).get("pricing") or {}
    existing_media = (existing or {}).get("media") or {}

    unit_status = _normal_status(form.get("unit_status"))
    cover_url = (existing or {}).get("cover_url")
    exterior_photo_url = existing_transport.get("exterior_photo_url")
    interior_photo_url = existing_transport.get("interior_photo_url")
    images = _dedupe_urls((existing or {}).get("images") or [])
    rental_images = list(existing_media.get("rental_images") or [])

    async def add_result(result: dict[str, Any] | None) -> str | None:
        if not result:
            return None
        rental_images.append(result)
        url = result.get("url")
        if url:
            images.append(url)
        return url

    try:
        uploaded_cover = await upload_rental_unit_image(files.get("cover_image"), unit_slug=final_slug, image_type="cover")
        cover_uploaded_url = await add_result(uploaded_cover)
        if cover_uploaded_url:
            cover_url = cover_uploaded_url

        exterior_results = await upload_rental_unit_images(files.get("exterior_photos"), unit_slug=final_slug, image_type="exterior", max_files=3)
        for index, result in enumerate(exterior_results):
            url = await add_result(result)
            if index == 0 and url:
                exterior_photo_url = url

        interior_results = await upload_rental_unit_images(files.get("interior_photos"), unit_slug=final_slug, image_type="interior", max_files=3)
        for index, result in enumerate(interior_results):
            url = await add_result(result)
            if index == 0 and url:
                interior_photo_url = url

        gallery_results = await upload_rental_unit_images(files.get("gallery_images"), unit_slug=final_slug, image_type="gallery", max_files=2)
        for result in gallery_results:
            await add_result(result)
    except R2StorageError:
        raise

    if cover_url and cover_url not in images:
        images.insert(0, cover_url)
    if exterior_photo_url and exterior_photo_url not in images:
        images.append(exterior_photo_url)
    if interior_photo_url and interior_photo_url not in images:
        images.append(interior_photo_url)
    images = _dedupe_urls(images)[:8]

    brand = _clean(form.get("brand"))
    model = _clean(form.get("model"))
    year = _clean(form.get("year"))
    passenger_capacity = _to_int(form.get("passenger_capacity"), 0) or 0
    luggage_capacity = _to_int(form.get("luggage_capacity"), 0) or 0
    currency = str(form.get("currency") or "IDR").upper()[:3]
    daily_price = _to_float(form.get("daily_price"), 0)
    deposit_amount = _to_float(form.get("deposit_amount"), 0)
    delivery_fee = _to_float(form.get("delivery_fee"), 0)
    min_days = _to_int(form.get("min_days"), 1) or 1
    documents_required = _split_lines(form.get("documents_required")) or DEFAULT_DOCUMENTS_REQUIRED
    terms = _split_lines(form.get("terms")) or DEFAULT_RENTAL_TERMS
    is_insurance_included = str(form.get("is_insurance_included") or "").lower() in {"true", "1", "yes", "on"}
    insurance_daily_fee = _to_float(form.get("insurance_daily_fee"), 0)
    insurance_coverage_notes = _clean(form.get("insurance_coverage_notes"))

    service_types = list((existing or {}).get("service_types") or [])
    if "rental" not in service_types:
        service_types.append("rental")

    doc = {
        "name": str(form.get("name") or "").strip(),
        "slug": final_slug,
        "category": "transport",
        "category_id": "transport",
        "service_types": service_types,
        "vendor_slug": _clean(form.get("vendor_slug")),
        "vendor_id": str(vendor.get("_id")) if vendor else None,
        "vendor_name": vendor.get("name") if vendor else None,
        "brand": brand,
        "model": model,
        "year": year,
        "plate_number": _clean(form.get("plate_number")),
        "description": _clean(form.get("description")) or (existing or {}).get("description"),
        "cover_url": cover_url,
        "images": images,
        "transport": {
            **existing_transport,
            "brand": brand,
            "model": model,
            "year": year,
            "plate_number": _clean(form.get("plate_number")),
            "unit_type": _normal_choice(form.get("unit_type"), UNIT_TYPES, "other"),
            "exterior_photo_url": exterior_photo_url,
            "interior_photo_url": interior_photo_url,
            "example_models": _split_lines(form.get("example_models")),
            "fleet_quantity": _to_int(form.get("fleet_quantity"), 1) or 1,
            "is_group_booking": True,
            "specifications": {
                "passenger_capacity": passenger_capacity,
                "luggage_capacity": luggage_capacity,
            },
        },
        "rental": {
            **existing_rental,
            "unit_status": unit_status,
            "unit_type": _normal_choice(form.get("unit_type"), UNIT_TYPES, "other"),
            "rental_type": _normal_choice(form.get("rental_type"), RENTAL_TYPES, "self_drive"),
            "transmission": _normal_choice(form.get("transmission"), TRANSMISSIONS, "automatic"),
            "fuel": _normal_choice(form.get("fuel"), FUELS, "petrol"),
            "documents_required": documents_required,
            "terms": terms,
            "is_available_on_request": unit_status != "available",
            "is_insurance_included": is_insurance_included,
            "insurance_daily_fee": insurance_daily_fee,
            "insurance_coverage_notes": insurance_coverage_notes,
        },
        "pricing": {
            **existing_pricing,
            "rental": {
                "currency": currency,
                "daily_price": daily_price,
                "unit": "per_day",
                "min_days": min_days,
                "deposit_amount": deposit_amount,
                "delivery_fee": delivery_fee,
            },
        },
        "media": {
            **existing_media,
            "rental_images": rental_images,
            "image_provider": "cloudflare_r2" if rental_images else existing_media.get("image_provider"),
        },
        "status": "active" if unit_status != "inactive" else "hidden",
        "unit_status": unit_status,
        "is_published": unit_status != "inactive",
        "is_insurance_included": is_insurance_included,
        "insurance_daily_fee": insurance_daily_fee,
        "insurance_coverage_notes": insurance_coverage_notes,
        "internal_notes": _clean(form.get("internal_notes")),
        "updated_at": _now(),
        **({"created_at": _now()} if not existing else {}),
    }
    return doc, final_slug


@router.get("/admin/rental", response_class=HTMLResponse, include_in_schema=False)
async def rental_root_redirect(admin: dict = Depends(require_admin)):
    return RedirectResponse(url="/admin/rental/dashboard", status_code=302)


@router.get("/admin/rental/dashboard", response_class=HTMLResponse)
async def rental_dashboard(request: Request, admin: dict = Depends(require_admin)):
    products = get_collection("products")
    bookings = get_collection("bookings")
    unit_query = _rental_unit_query()
    booking_query = await _rental_booking_base_query()
    stats = {
        "total_units": await products.count_documents(unit_query),
        "available_units": await products.count_documents({"$and": [unit_query, _unit_status_query("available")]}),
        "booked_units": await products.count_documents({"$and": [unit_query, _unit_status_query("booked")]}),
        "maintenance_units": await products.count_documents({"$and": [unit_query, _unit_status_query("maintenance")]}),
        "inactive_units": await products.count_documents({"$and": [unit_query, {"$or": [_unit_status_query("inactive"), {"is_published": False}]}]}),
        "total_bookings": await bookings.count_documents(booking_query),
        "awaiting_handover": await bookings.count_documents({"$and": [booking_query, {"fulfillment.status": "awaiting_handover"}]}),
        "active_rentals": await bookings.count_documents({"$and": [booking_query, {"$or": [{"status": "rental_active"}, {"fulfillment.status": "handover_verified"}]}]}),
        "return_pending": await bookings.count_documents({"$and": [booking_query, {"status": "return_pending"}]}),
    }
    vendors = await _load_vendors()
    recent_unit_docs = await products.find(unit_query).sort("updated_at", -1).to_list(length=6)
    recent_docs = await bookings.find(booking_query).sort("updated_at", -1).to_list(length=8)
    return templates.TemplateResponse(
        "admin/rental/dashboard.html",
        _context(
            request,
            admin,
            title="Rental Dashboard",
            stats=stats,
            recent_units=[_prepare_unit(doc, _vendor_by_slug(vendors)) for doc in recent_unit_docs],
            recent_bookings=[_prepare_booking(doc) for doc in recent_docs],
        ),
    )


@router.get("/admin/rental/units", response_class=HTMLResponse)
async def rental_units(
    request: Request,
    q: str = Query(""),
    status: str = Query("all"),
    vendor: str = Query("all"),
    admin: dict = Depends(require_admin),
):
    base_query = _rental_unit_query()
    ands: list[dict[str, Any]] = [base_query]
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        ands.append({"$or": [{"name": rx}, {"slug": rx}, {"brand": rx}, {"model": rx}, {"plate_number": rx}, {"vendor_name": rx}, {"vendor_slug": rx}]})
    if status != "all":
        ands.append(_unit_status_query(status))
    if vendor != "all":
        ands.append({"vendor_slug": vendor})
    query = {"$and": ands}

    vendors = await _load_vendors()
    docs = await get_collection("products").find(query).sort("updated_at", -1).to_list(length=500)
    units = [_prepare_unit(doc, _vendor_by_slug(vendors)) for doc in docs]
    col = get_collection("products")
    stats = {
        "total": await col.count_documents(base_query),
        "available": await col.count_documents({"$and": [base_query, _unit_status_query("available")]}),
        "booked": await col.count_documents({"$and": [base_query, _unit_status_query("booked")]}),
        "maintenance": await col.count_documents({"$and": [base_query, _unit_status_query("maintenance")]}),
    }
    return templates.TemplateResponse(
        "admin/rental/units.html",
        _context(request, admin, title="Rental Units", units=units, vendors=vendors, stats=stats, current_q=q, current_status=status, current_vendor=vendor),
    )


@router.get("/admin/rental/units/create", response_class=HTMLResponse)
@router.get("/admin/rental-units/create", response_class=HTMLResponse, include_in_schema=False)
async def rental_unit_create_page(request: Request, admin: dict = Depends(require_admin)):
    return templates.TemplateResponse(
        "admin/rental/unit_form.html",
        _context(request, admin, title="Add Rental Unit", mode="create", unit={}, vendors=await _load_vendors(), error=None),
    )


@router.post("/admin/rental/units/create", response_class=HTMLResponse)
@router.post("/admin/rental-units/create", response_class=HTMLResponse, include_in_schema=False)
async def rental_unit_create(
    request: Request,
    admin: dict = Depends(require_admin),
    cover_image: UploadFile | None = File(None),
    exterior_photos: list[UploadFile] | None = File(None),
    interior_photos: list[UploadFile] | None = File(None),
    gallery_images: list[UploadFile] | None = File(None),
    name: str = Form(...),
    slug: str = Form(""),
    vendor_slug: str = Form(""),
    brand: str = Form(""),
    model: str = Form(""),
    year: str = Form(""),
    plate_number: str = Form(""),
    unit_type: str = Form("other"),
    rental_type: str = Form("self_drive"),
    transmission: str = Form("automatic"),
    fuel: str = Form("petrol"),
    passenger_capacity: str = Form("0"),
    luggage_capacity: str = Form("0"),
    daily_price: str = Form("0"),
    deposit_amount: str = Form("0"),
    delivery_fee: str = Form("0"),
    min_days: str = Form("1"),
    currency: str = Form("IDR"),
    documents_required: str = Form(""),
    terms: str = Form(""),
    unit_status: str = Form("available"),
    is_insurance_included: str = Form("false"),
    insurance_daily_fee: str = Form("0"),
    insurance_coverage_notes: str = Form(""),
    description: str = Form(""),
    internal_notes: str = Form(""),
):
    form = dict(locals())
    try:
        doc, final_slug = await _build_unit_doc(None, form, {"cover_image": cover_image, "exterior_photos": exterior_photos, "interior_photos": interior_photos, "gallery_images": gallery_images})
    except R2StorageError as exc:
        return templates.TemplateResponse(
            "admin/rental/unit_form.html",
            _context(request, admin, title="Add Rental Unit", mode="create", unit=form, vendors=await _load_vendors(), error=str(exc)),
            status_code=400,
        )
    await get_collection("products").insert_one(doc)
    return RedirectResponse(url=f"/admin/rental/units/{final_slug}/edit?created=1", status_code=303)


@router.get("/admin/rental/units/{slug}/edit", response_class=HTMLResponse)
@router.get("/admin/rental-units/{slug}/edit", response_class=HTMLResponse, include_in_schema=False)
async def rental_unit_edit_page(request: Request, slug: str, admin: dict = Depends(require_admin)):
    vendors = await _load_vendors()
    doc = await get_collection("products").find_one({"slug": slug})
    if not doc:
        raise HTTPException(status_code=404, detail="Rental unit not found")
    unit = _prepare_unit(doc, _vendor_by_slug(vendors))
    return templates.TemplateResponse(
        "admin/rental/unit_form.html",
        _context(request, admin, title=f"Edit {unit.get('name')}", mode="edit", unit=unit, vendors=vendors, error=None),
    )


@router.post("/admin/rental/units/{slug}/edit", response_class=HTMLResponse)
@router.post("/admin/rental-units/{slug}/edit", response_class=HTMLResponse, include_in_schema=False)
async def rental_unit_update(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
    cover_image: UploadFile | None = File(None),
    exterior_photos: list[UploadFile] | None = File(None),
    interior_photos: list[UploadFile] | None = File(None),
    gallery_images: list[UploadFile] | None = File(None),
    name: str = Form(...),
    new_slug: str = Form("", alias="slug"),
    vendor_slug: str = Form(""),
    brand: str = Form(""),
    model: str = Form(""),
    year: str = Form(""),
    plate_number: str = Form(""),
    unit_type: str = Form("other"),
    rental_type: str = Form("self_drive"),
    transmission: str = Form("automatic"),
    fuel: str = Form("petrol"),
    passenger_capacity: str = Form("0"),
    luggage_capacity: str = Form("0"),
    daily_price: str = Form("0"),
    deposit_amount: str = Form("0"),
    delivery_fee: str = Form("0"),
    min_days: str = Form("1"),
    currency: str = Form("IDR"),
    documents_required: str = Form(""),
    terms: str = Form(""),
    unit_status: str = Form("available"),
    is_insurance_included: str = Form("false"),
    insurance_daily_fee: str = Form("0"),
    insurance_coverage_notes: str = Form(""),
    description: str = Form(""),
    internal_notes: str = Form(""),
):
    col = get_collection("products")
    existing = await col.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Rental unit not found")
    form = dict(locals())
    form["slug"] = new_slug or slug
    try:
        doc, final_slug = await _build_unit_doc(existing, form, {"cover_image": cover_image, "exterior_photos": exterior_photos, "interior_photos": interior_photos, "gallery_images": gallery_images})
    except R2StorageError as exc:
        vendors = await _load_vendors()
        unit = _prepare_unit(existing, _vendor_by_slug(vendors))
        unit.update(form)
        return templates.TemplateResponse(
            "admin/rental/unit_form.html",
            _context(request, admin, title=f"Edit {unit.get('name')}", mode="edit", unit=unit, vendors=vendors, error=str(exc)),
            status_code=400,
        )
    await col.update_one({"slug": slug}, {"$set": doc})
    return RedirectResponse(url=f"/admin/rental/units/{final_slug}/edit?updated=1", status_code=303)


@router.post("/admin/rental/units/{slug}/status", response_class=HTMLResponse)
async def rental_unit_status(slug: str, unit_status: str = Form(...), admin: dict = Depends(require_admin)):
    status = _normal_status(unit_status)
    await get_collection("products").update_one(
        {"slug": slug},
        {
            "$set": {
                "unit_status": status,
                "rental.unit_status": status,
                "rental.is_available_on_request": status != "available",
                "status": "active" if status != "inactive" else "hidden",
                "is_published": status != "inactive",
                "updated_at": _now(),
            }
        },
    )
    return RedirectResponse(url="/admin/rental/units?status_updated=1", status_code=303)


@router.get("/admin/rental/bookings", response_class=HTMLResponse)
async def rental_bookings(
    request: Request,
    q: str = Query(""),
    status: str = Query("all"),
    handover: str = Query("all"),
    admin: dict = Depends(require_admin),
):
    base_query = await _rental_booking_base_query()
    ands: list[dict[str, Any]] = [base_query]
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        ands.append({"$or": [{"booking_code": rx}, {"customer_name": rx}, {"customer.email": rx}, {"customer.phone": rx}, {"product_name": rx}, {"rental.unit_name": rx}]})
    if status != "all":
        ands.append({"status": status})
    if handover != "all":
        ands.append({"fulfillment.status": handover})
    query = {"$and": ands}
    docs = await get_collection("bookings").find(query).sort("created_at", -1).to_list(length=500)
    bookings = [_prepare_booking(doc) for doc in docs]
    return templates.TemplateResponse(
        "admin/rental/bookings.html",
        _context(request, admin, title="Rental Bookings", bookings=bookings, current_q=q, current_status=status, current_handover=handover),
    )


@router.get("/admin/rental/bookings/{booking_id}", response_class=HTMLResponse)
async def rental_booking_detail(request: Request, booking_id: str, admin: dict = Depends(require_admin)):
    doc = await get_collection("bookings").find_one(_doc_id_query(booking_id))
    if not doc:
        raise HTTPException(status_code=404, detail="Rental booking not found")
    booking = _prepare_booking(doc)
    return templates.TemplateResponse(
        "admin/rental/booking_detail.html",
        _context(request, admin, title=f"Rental Booking {booking.get('booking_code') or booking_id}", booking=booking),
    )


@router.post("/admin/rental/bookings/{booking_id}/handover/generate", response_class=HTMLResponse)
async def rental_handover_generate(booking_id: str, admin: dict = Depends(require_admin)):
    col = get_collection("bookings")
    existing = await col.find_one(_doc_id_query(booking_id))
    if not existing:
        raise HTTPException(status_code=404, detail="Rental booking not found")
    otp, fulfillment = generate_ride_otp(existing.get("fulfillment") or {})
    history = [
        *(existing.get("status_history") or []),
        {"status": "awaiting_handover", "at": _now(), "by": admin.get("sub") or "admin", "note": "Ride OTP generated from admin rental"},
    ]
    await col.update_one(
        {"_id": existing["_id"]},
        {"$set": {"fulfillment": fulfillment, "status": "awaiting_handover", "status_history": history, "updated_at": _now()}},
    )
    code = existing.get("booking_code") or str(existing["_id"])
    return RedirectResponse(url=f"/admin/rental/bookings/{code}?otp_generated=1&otp={otp}", status_code=303)


@router.post("/admin/rental/bookings/{booking_id}/handover/verify", response_class=HTMLResponse)
async def rental_handover_verify(booking_id: str, ride_otp: str = Form(...), admin: dict = Depends(require_admin)):
    col = get_collection("bookings")
    existing = await col.find_one(_doc_id_query(booking_id))
    if not existing:
        raise HTTPException(status_code=404, detail="Rental booking not found")
    result = verify_ride_otp(existing, ride_otp, verified_by=admin.get("sub") or admin.get("name") or "admin")
    update_doc: dict[str, Any] = {"$set": result.set_values}
    if result.verified:
        history = [
            *(existing.get("status_history") or []),
            {"status": "rental_active", "at": _now(), "by": admin.get("sub") or "admin", "note": "Ride OTP verified"},
        ]
        update_doc["$set"]["status_history"] = history
    await col.update_one({"_id": existing["_id"]}, update_doc)
    code = existing.get("booking_code") or str(existing["_id"])
    flag = "otp_verified=1" if result.verified else f"otp_error={result.reason}"
    return RedirectResponse(url=f"/admin/rental/bookings/{code}?{flag}", status_code=303)


@router.get("/admin/rental/handover", response_class=HTMLResponse)
async def rental_handover_page(request: Request, admin: dict = Depends(require_admin)):
    base_query = await _rental_booking_base_query()
    query = {"$and": [base_query, {"$or": [{"fulfillment.type": "rental_handover"}, {"status": {"$in": ["awaiting_handover", "rental_active"]}}]}]}
    docs = await get_collection("bookings").find(query).sort("updated_at", -1).to_list(length=500)
    bookings = [_prepare_booking(doc) for doc in docs]
    return templates.TemplateResponse(
        "admin/rental/handover.html",
        _context(request, admin, title="Rental Handover OTP", bookings=bookings),
    )
