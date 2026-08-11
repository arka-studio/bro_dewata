from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from bson import ObjectId
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.core.user_session import get_current_customer_user_api
from app.routes import admin_products
from app.services.midtrans_service import midtrans_service
from app.services.payment_service import (
    create_payment_for_booking,
    ensure_ride_otp_for_booking,
    get_payment_by_code,
    get_payment_by_order_id,
    now_utc,
    update_payment_from_midtrans_payload,
)

router = admin_products.router
logger = logging.getLogger(__name__)

templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

PAYMENT_METHOD_GROUPS: list[dict[str, Any]] = [
    {
        "id": "ewallet",
        "label": "E-Wallet & QRIS",
        "description": "Pay with e-wallets or QRIS-supported apps.",
        "icon": "account_balance_wallet",
        "methods": [
            {"id": "gopay", "label": "GoPay", "category": "E-Wallet", "description": "Continue securely with GoPay.", "enabled_payments": ["gopay"], "badge": "GoPay", "logo_label": "gopay", "logo_class": "gopay"},
            {"id": "ovo_qris", "label": "OVO", "category": "E-Wallet via QRIS", "description": "Use OVO by scanning the secure QRIS payment code.", "enabled_payments": ["other_qris"], "badge": "OVO", "logo_label": "OVO", "logo_class": "ovo"},
            {"id": "dana_qris", "label": "DANA", "category": "E-Wallet via QRIS", "description": "Use DANA by scanning the secure QRIS payment code.", "enabled_payments": ["other_qris"], "badge": "DANA", "logo_label": "DANA", "logo_class": "dana"},
            {"id": "shopeepay", "label": "ShopeePay", "category": "E-Wallet", "description": "Continue securely with ShopeePay.", "enabled_payments": ["shopeepay"], "badge": "ShopeePay", "logo_label": "ShopeePay", "logo_class": "shopeepay"},
            {"id": "qris", "label": "QRIS", "category": "QR Payment", "description": "Scan QRIS from supported banking or e-wallet apps.", "enabled_payments": ["other_qris"], "badge": "QRIS", "logo_label": "QRIS", "logo_class": "qris"},
        ],
    },
    {
        "id": "virtual_account",
        "label": "Virtual Account",
        "description": "Pay from mobile banking, internet banking, or ATM transfer.",
        "icon": "account_balance",
        "methods": [
            {"id": "bca_va", "label": "BCA Virtual Account", "category": "Bank Transfer", "description": "Pay using BCA mobile banking, internet banking, or ATM transfer.", "enabled_payments": ["bca_va"], "badge": "BCA", "logo_label": "BCA", "logo_class": "bca"},
            {"id": "bni_va", "label": "BNI Virtual Account", "category": "Bank Transfer", "description": "Pay using BNI mobile banking, internet banking, or ATM transfer.", "enabled_payments": ["bni_va"], "badge": "BNI", "logo_label": "BNI", "logo_class": "bni"},
            {"id": "bri_va", "label": "BRI Virtual Account", "category": "Bank Transfer", "description": "Pay using BRI mobile banking, internet banking, or ATM transfer.", "enabled_payments": ["bri_va"], "badge": "BRI", "logo_label": "BRI", "logo_class": "bri"},
            {"id": "mandiri_va", "label": "Mandiri Virtual Account", "category": "Bank Transfer", "description": "Pay using Mandiri mobile banking, internet banking, or ATM transfer.", "enabled_payments": ["echannel"], "badge": "Mandiri", "logo_label": "Mandiri", "logo_class": "mandiri"},
        ],
    },
    {
        "id": "card",
        "label": "Credit/Debit Card",
        "description": "Pay securely by card.",
        "icon": "credit_card",
        "methods": [
            {"id": "credit_card", "label": "Credit Card", "category": "Card", "description": "Pay securely by Visa, Mastercard, JCB, or supported card networks.", "enabled_payments": ["credit_card"], "badge": "Card", "logo_label": "VISA MC JCB", "logo_class": "card"},
        ],
    },
]

PAYMENT_METHODS: dict[str, dict[str, Any]] = {method["id"]: method for group in PAYMENT_METHOD_GROUPS for method in group["methods"]}

SERVICE_LABEL = {
    "airport_transfer": "Airport Transfer",
    "private_drop_off": "Private Drop Off",
    "rental": "Car Rental",
}

FALLBACK_SUMMARY_IMAGE = "/static/uploads/units/tier-standart-b04bf6.webp"


def _json_safe(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    return value


def _serialize_payment(payment: dict | None) -> dict | None:
    if not payment:
        return None
    return _json_safe(payment)


def _object_id_or_404(value: str) -> ObjectId:
    if not ObjectId.is_valid(str(value)):
        raise HTTPException(status_code=404, detail="Booking not found")
    return ObjectId(str(value))


def _service_label(service_type: str | None) -> str:
    return SERVICE_LABEL.get(str(service_type or ""), "Bro Dewata Service")


def _customer_owns_booking(booking: dict[str, Any], customer_user: dict[str, Any]) -> bool:
    uid = str(customer_user.get("sub") or "").strip()
    email = str(customer_user.get("email") or "").strip().lower()
    booking_uid = str(booking.get("customer_uid") or "").strip()
    booking_email = str(booking.get("customer_email") or "").strip().lower()
    nested_email = str((booking.get("customer") or {}).get("email") or "").strip().lower()
    if uid:
        return bool(booking_uid and uid == booking_uid)
    return bool(email and email in {booking_email, nested_email})


def _payment_amount(booking: dict[str, Any]) -> int:
    pricing = booking.get("pricing") or {}
    for key in ["payable_amount", "total", "final_amount", "amount", "total_estimate"]:
        try:
            value = float(pricing.get(key) or 0)
            if value > 0:
                return int(round(value))
        except Exception:
            continue
    payment = booking.get("payment") or {}
    try:
        value = float(payment.get("gross_amount") or 0)
        if value > 0:
            return int(round(value))
    except Exception:
        pass
    return 0


def _payment_item_details(booking: dict[str, Any], total_amount: int) -> list[dict[str, Any]]:
    existing_items = booking.get("payment_item_details") or []
    if existing_items:
        return _json_safe(existing_items)
    service_type = str(booking.get("service_type") or "transport")
    vehicle = booking.get("selected_vehicle") or {}
    service_label = _service_label(service_type)
    vehicle_label = booking.get("product_name") or vehicle.get("label") or vehicle.get("name") or "Private Vehicle"
    return [{"id": service_type[:50], "name": f"{service_label} - {vehicle_label}"[:50], "price": total_amount, "quantity": 1}]


def _booking_summary(booking: dict[str, Any]) -> dict[str, Any]:
    request_details = booking.get("request_details") or {}
    route = booking.get("route") or {}
    selected_vehicle = booking.get("selected_vehicle") or {}
    selected_stops = booking.get("selected_stops") or []
    service_type = str(booking.get("service_type") or "")
    pickup = (route.get("pickup") or {}).get("name") or request_details.get("pickup_name") or booking.get("pickup_location") or "Pickup"
    destination = (route.get("destination") or {}).get("name") or request_details.get("destination_name") or booking.get("dropoff_location") or "Destination"
    vehicle_name = booking.get("product_name") or selected_vehicle.get("label") or selected_vehicle.get("name") or "Private Vehicle"
    pricing = booking.get("pricing") or {}
    payment_info = booking.get("payment") or {}
    currency = str(pricing.get("currency") or payment_info.get("currency") or "USD").upper()

    if service_type == "rental":
        rental_details = booking.get("rental_details") or {}
        rental_days = int(pricing.get("chargeable_days") or pricing.get("rental_days") or pricing.get("selected_days") or 1)
        passengers = selected_vehicle.get("passenger_capacity") or request_details.get("adults") or booking.get("guest_count") or 1
        luggage = selected_vehicle.get("luggage_capacity") or request_details.get("luggage") or 0
        
        daily_rate = pricing.get("daily_price") or pricing.get("daily_rate") or pricing.get("base_price_per_day")
        subtotal = pricing.get("subtotal") or (daily_rate * rental_days if daily_rate else None)
        delivery_fee = pricing.get("delivery_fee") or 0
        deposit_amount = pricing.get("deposit_amount") or 100
        pay_now_discount = pricing.get("pay_now_discount") or 0
        add_ons = pricing.get("add_ons_breakdown") or []
        duration_hours = (pricing.get("billing") or {}).get("duration_hours") or (rental_days * 24)

        return {
            "service": _service_label(service_type),
            "pickup": pickup,
            "destination": destination,
            "date": rental_details.get("start_date") or request_details.get("date") or booking.get("travel_date") or "-",
            "time": rental_details.get("start_time") or request_details.get("time") or "-",
            "return_date": rental_details.get("end_date") or request_details.get("return_date") or "",
            "return_time": rental_details.get("end_time") or request_details.get("return_time") or "",
            "passengers": f"{passengers} seats",
            "luggage": f"{luggage} bags" if luggage else "",
            "vehicle": vehicle_name,
            "stops": f"{rental_days} day(s)",
            "currency": currency,
            "daily_rate": daily_rate,
            "rental_days": rental_days,
            "rental_charge": subtotal,
            "delivery_fee": delivery_fee,
            "deposit_amount": deposit_amount,
            "pay_now_discount": pay_now_discount,
            "add_ons": add_ons,
            "duration_text": f"{int(duration_hours)} hours" if duration_hours else f"{rental_days * 24} hours",
        }

    return {
        "service": _service_label(service_type),
        "pickup": pickup,
        "destination": destination,
        "date": request_details.get("date") or "-",
        "time": request_details.get("time") or "-",
        "passengers": f"{request_details.get('adults') or 1} adults",
        "luggage": f"{request_details.get('luggage') or 0} bags",
        "vehicle": vehicle_name,
        "stops": ", ".join([stop.get("name", "Stop") for stop in selected_stops]) if selected_stops else "No extra stop",
        "currency": currency,
        "daily_rate": None,
        "rental_days": 1,
        "rental_charge": None,
        "delivery_fee": 0,
        "deposit_amount": None,
        "pay_now_discount": 0,
        "add_ons": [],
        "duration_text": "",
    }


def _public_asset_url(path: str | None) -> str:
    value = str(path or "").strip()
    if not value:
        return ""
    if value.startswith(("http://", "https://", "/")):
        return value
    return f"/{value}"


def _first_rental_media_url(product: dict[str, Any]) -> str:
    media = product.get("media") or {}
    for item in media.get("rental_images") or []:
        value = item.get("url") if isinstance(item, dict) else item
        url = _public_asset_url(value)
        if url:
            return url
    for value in product.get("images") or []:
        url = _public_asset_url(value)
        if url:
            return url
    return ""


def _booking_summary_image_url(booking: dict[str, Any] | None) -> str:
    if not booking:
        return FALLBACK_SUMMARY_IMAGE
    vehicle = booking.get("selected_vehicle") or {}
    for key in ("cover_url", "image", "image_url", "exterior_photo_url", "photo_url"):
        value = vehicle.get(key)
        if value:
            return _public_asset_url(value)
    for key in ("cover_url", "image", "image_url", "exterior_photo_url", "interior_photo_url"):
        value = booking.get(key)
        if value:
            return _public_asset_url(value)
    return FALLBACK_SUMMARY_IMAGE


async def _rental_product_summary_image_url(booking: dict[str, Any] | None) -> str:
    if not booking or str(booking.get("service_type") or booking.get("module") or "") != "rental":
        return ""
    vehicle = booking.get("selected_vehicle") or {}
    slug = str(booking.get("product_slug") or vehicle.get("slug") or "").strip()
    if not slug:
        return ""
    product = await get_collection("products").find_one(
        {
            "slug": slug,
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        }
    )
    if not product:
        return ""
    transport = product.get("transport") or {}
    candidates = [
        product.get("cover_url"),
        transport.get("exterior_photo_url"),
        transport.get("interior_photo_url"),
        _first_rental_media_url(product),
    ]
    for value in candidates:
        url = _public_asset_url(value)
        if url:
            return url
    return ""


async def _booking_summary_image_url_async(booking: dict[str, Any] | None) -> str:
    product_image = await _rental_product_summary_image_url(booking)
    if product_image:
        await _persist_booking_summary_image(booking, product_image)
        return product_image
    return _booking_summary_image_url(booking)


async def _persist_booking_summary_image(booking: dict[str, Any] | None, image_url: str) -> None:
    if not booking or not image_url:
        return
    booking_id = booking.get("_id")
    if not isinstance(booking_id, ObjectId):
        if not ObjectId.is_valid(str(booking_id)):
            return
        booking_id = ObjectId(str(booking_id))
    try:
        await get_collection("bookings").update_one(
            {"_id": booking_id},
            {
                "$set": {
                    "cover_url": image_url,
                    "image": image_url,
                    "selected_vehicle.cover_url": image_url,
                    "selected_vehicle.image": image_url,
                    "selected_vehicle.image_url": image_url,
                    "updated_at": now_utc(),
                }
            },
        )
    except Exception as exc:
        logger.warning("Unable to persist booking summary image for %s: %s", booking_id, exc)


def _booking_vehicle_label(booking: dict[str, Any] | None) -> str:
    booking = booking or {}
    vehicle = booking.get("selected_vehicle") or {}
    return str(booking.get("product_name") or vehicle.get("label") or vehicle.get("name") or "Detail Pesanan")


def _iso_datetime(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _payment_deadline_iso(booking: dict[str, Any], latest_payment: dict[str, Any] | None) -> str:
    latest_payment = latest_payment or {}
    payment_expires_at = latest_payment.get("expires_at")
    if payment_expires_at:
        return _iso_datetime(payment_expires_at)
    availability = booking.get("availability") or {}
    hold_expires_at = availability.get("hold_expires_at")
    if hold_expires_at:
        return _iso_datetime(hold_expires_at)
    payment = booking.get("payment") or {}
    return _iso_datetime(payment.get("expires_at"))


async def _booking_for_payment(payment: dict[str, Any] | None) -> dict[str, Any] | None:
    source = (payment or {}).get("source") or {}
    source_id = source.get("id")
    if source_id:
        if isinstance(source_id, ObjectId):
            query_id = source_id
        elif ObjectId.is_valid(str(source_id)):
            query_id = ObjectId(str(source_id))
        else:
            query_id = source_id
        booking = await get_collection(str(source.get("collection") or "bookings")).find_one({"_id": query_id})
        if booking:
            return booking
    booking_code = str(source.get("booking_code") or "").strip()
    if booking_code:
        return await get_collection(str(source.get("collection") or "bookings")).find_one({"booking_code": booking_code})
    return None


def _customer_booking_page_url(payment: dict[str, Any] | None = None) -> str:
    source = (payment or {}).get("source") or {}
    booking_code = str(source.get("booking_code") or "").strip()
    if booking_code:
        return f"/account/bookings/{quote(booking_code, safe='')}"
    return "/account/bookings"


def _payment_process_page_url(payment: dict[str, Any] | None = None) -> str:
    payment_code = str((payment or {}).get("payment_code") or "").strip()
    if payment_code:
        return f"/payments/{quote(payment_code, safe='')}/process"
    return _customer_booking_page_url(payment)


async def _get_booking_or_404(booking_id: str) -> tuple[ObjectId, dict[str, Any]]:
    booking_oid = _object_id_or_404(booking_id)
    booking = await get_collection("bookings").find_one({"_id": booking_oid})
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking_oid, booking


def _payment_method_groups() -> list[dict[str, Any]]:
    return PAYMENT_METHOD_GROUPS


def _payment_method_list() -> list[dict[str, Any]]:
    return list(PAYMENT_METHODS.values())


async def _find_reusable_payment(booking_oid: ObjectId, payment_method: str) -> dict[str, Any] | None:
    return await get_collection("payments").find_one(
        {
            "source.collection": "bookings",
            "source.id": booking_oid,
            "selected_payment_method": payment_method,
            "status": {"$in": ["pending", "payment_review"]},
            "expires_at": {"$gt": now_utc()},
            "$or": [
                {"midtrans.snap_token": {"$exists": True, "$nin": [None, ""]}},
                {"checkout_action.type": {"$in": ["present_to_customer", "redirect"]}},
            ],
        },
        sort=[("created_at", -1)],
    )


async def _sync_pending_payment(payment: dict[str, Any] | None) -> dict[str, Any] | None:
    if not payment or payment.get("status") not in {"pending", "payment_review"}:
        return payment
    order_id = str((payment.get("midtrans") or {}).get("order_id") or "").strip()
    if not order_id:
        return payment
    try:
        payload = await midtrans_service.get_transaction_status(order_id)
        return await update_payment_from_midtrans_payload(payload, verified=True) or payment
    except Exception as exc:
        logger.warning("Unable to sync Midtrans status for %s: %s", order_id, exc)
        return payment


@router.get("/payments/finish", response_class=HTMLResponse, tags=["Payments"])
async def payment_finish(request: Request, order_id: str = ""):
    payment = await get_payment_by_order_id(order_id) if order_id else None
    payment = await _sync_pending_payment(payment)
    if payment and payment.get("status") == "paid":
        return RedirectResponse(url=_payment_process_page_url(payment), status_code=303)
    return templates.TemplateResponse("public/payment_return.html", {"request": request, "title": "Payment Finish - Bro Dewata", "description": "Your Bro Dewata payment is being processed.", "state": "finish", "payment": payment})


@router.get("/payments/unfinish", response_class=HTMLResponse, tags=["Payments"])
async def payment_unfinish(request: Request, order_id: str = ""):
    payment = await get_payment_by_order_id(order_id) if order_id else None
    return templates.TemplateResponse("public/payment_return.html", {"request": request, "title": "Payment Pending - Bro Dewata", "description": "Your Bro Dewata payment is not completed yet.", "state": "unfinish", "payment": payment})


@router.get("/payments/error", response_class=HTMLResponse, tags=["Payments"])
async def payment_error(request: Request, order_id: str = ""):
    payment = await get_payment_by_order_id(order_id) if order_id else None
    return templates.TemplateResponse("public/payment_return.html", {"request": request, "title": "Payment Error - Bro Dewata", "description": "Your Bro Dewata payment could not be completed.", "state": "error", "payment": payment})


@router.get("/payments/{payment_code}/process", response_class=HTMLResponse, tags=["Payments"])
async def payment_process_page(request: Request, payment_code: str):
    payment = await get_payment_by_code(payment_code)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment = await _sync_pending_payment(payment)
    if payment and payment.get("status") != "paid":
        return RedirectResponse(url=f"/payments/{quote(payment_code, safe='')}", status_code=303)
    booking = await _booking_for_payment(payment)
    summary_image_url = await _booking_summary_image_url_async(booking)
    return templates.TemplateResponse("public/payment_process.html", {"request": request, "title": "Payment Confirmed - Bro Dewata", "description": "Your payment has been confirmed. Preparing your booking details.", "payment": payment, "booking_page_url": _customer_booking_page_url(payment), "summary_image_url": summary_image_url, "summary_image_alt": _booking_vehicle_label(booking)})


@router.get("/payments/{payment_code}", response_class=HTMLResponse, tags=["Payments"])
async def payment_status_page(request: Request, payment_code: str):
    payment = await get_payment_by_code(payment_code)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment = await _sync_pending_payment(payment)
    if payment and payment.get("status") == "paid":
        return RedirectResponse(url=_payment_process_page_url(payment), status_code=303)
    booking = await _booking_for_payment(payment)
    summary_image_url = await _booking_summary_image_url_async(booking)
    return templates.TemplateResponse("public/payment_status.html", {"request": request, "title": f"Payment {payment_code} - Bro Dewata", "description": "Complete or check your Bro Dewata payment status.", "payment": payment, "summary_image_url": summary_image_url, "summary_image_alt": _booking_vehicle_label(booking), "midtrans_client_key": settings.MIDTRANS_CLIENT_KEY, "is_production": settings.MIDTRANS_IS_PRODUCTION})


def _is_indonesian_phone(phone_str: str | None) -> bool:
    if not phone_str:
        return True
    clean = str(phone_str).strip().lstrip("+").strip()
    if not clean:
        return True
    return clean.startswith("62") or clean.startswith("0")


@router.get("/bookings/{booking_id}/payment-method", response_class=HTMLResponse, tags=["Payments"])
async def booking_payment_method_page(request: Request, booking_id: str):
    booking_oid, booking = await _get_booking_or_404(booking_id)
    total_amount = _payment_amount(booking)
    if total_amount <= 0:
        raise HTTPException(status_code=422, detail="Booking amount is not ready")

    latest_payment = await get_collection("payments").find_one({"source.collection": "bookings", "source.id": booking_oid}, sort=[("created_at", -1)])
    payment_expires_at = _payment_deadline_iso(booking, latest_payment)
    summary_image_url = await _booking_summary_image_url_async(booking)
    groups = _payment_method_groups()

    customer_phone = (
        booking.get("customer_whatsapp")
        or (booking.get("customer") or {}).get("whatsapp")
        or booking.get("whatsapp")
        or booking.get("customer_phone")
        or (booking.get("customer") or {}).get("phone")
        or booking.get("phone")
    )
    if not _is_indonesian_phone(customer_phone):
        groups = [g for g in groups if g.get("id") == "card"]

    return templates.TemplateResponse(
        "public/payment_method_selection.html",
        {
            "request": request,
            "title": "Choose Payment Method - Bro Dewata",
            "description": "Choose one payment method before continuing to secure checkout.",
            "booking": booking,
            "booking_id": str(booking_oid),
            "booking_summary": _booking_summary(booking),
            "total_amount": total_amount,
            "payment_method_groups": groups,
            "payment_methods": [m for g in groups for m in g.get("methods") or []],
            "latest_payment": latest_payment,
            "payment_expires_at": payment_expires_at,
            "summary_image_url": summary_image_url,
            "summary_image_alt": _booking_vehicle_label(booking),
            "midtrans_client_key": settings.MIDTRANS_CLIENT_KEY,
            "is_production": settings.MIDTRANS_IS_PRODUCTION,
        },
    )


@router.post("/api/bookings/{booking_id}/snap-token", tags=["Payments"])
async def create_booking_snap_token(booking_id: str, request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid payment method payload") from exc

    payment_method = str(payload.get("payment_method") or "").strip()
    method_config = PAYMENT_METHODS.get(payment_method)
    if not method_config:
        raise HTTPException(status_code=422, detail="Unsupported payment method")

    booking_oid, booking = await _get_booking_or_404(booking_id)
    if booking.get("payment_status") == "paid":
        raise HTTPException(status_code=409, detail="This booking is already paid")

    total_amount = _payment_amount(booking)
    if total_amount <= 0:
        raise HTTPException(status_code=422, detail="Booking amount is not ready")

    reusable_payment = await _find_reusable_payment(booking_oid, payment_method)
    if reusable_payment:
        midtrans = reusable_payment.get("midtrans") or {}
        order_id = midtrans.get("order_id")
        return JSONResponse({"ok": True, "reused": True, "payment": _serialize_payment(reusable_payment), "payment_code": reusable_payment.get("payment_code"), "payment_status_url": f"/payments/{reusable_payment.get('payment_code')}", "snap_token": midtrans.get("snap_token"), "redirect_url": midtrans.get("redirect_url"), "order_id": order_id, "enabled_payments": method_config["enabled_payments"], "selected_payment_method": payment_method, "finish_url": f"/payments/finish?order_id={order_id}", "unfinish_url": f"/payments/unfinish?order_id={order_id}", "error_url": f"/payments/error?order_id={order_id}"})

    customer = booking.get("customer") or {}
    item_details = _payment_item_details(booking, total_amount)
    try:
        payment = await create_payment_for_booking(module=str(booking.get("service_type") or "booking"), booking_id=booking_oid, booking_code=str(booking.get("booking_code") or ""), customer=customer, gross_amount=total_amount, item_details=item_details, booking_collection="bookings", payment_mode="full_payment", metadata={"selected_payment_method": payment_method}, enabled_payments=method_config["enabled_payments"], selected_payment_method=payment_method)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    midtrans = payment.get("midtrans") or {}
    snap_token = midtrans.get("snap_token")
    order_id = midtrans.get("order_id")
    if not snap_token:
        raise HTTPException(status_code=503, detail=midtrans.get("error") or "Secure checkout token is not available")
    return JSONResponse({"ok": True, "reused": False, "payment": _serialize_payment(payment), "payment_code": payment.get("payment_code"), "payment_status_url": f"/payments/{payment.get('payment_code')}", "snap_token": snap_token, "redirect_url": midtrans.get("redirect_url"), "order_id": order_id, "enabled_payments": method_config["enabled_payments"], "selected_payment_method": payment_method, "finish_url": f"/payments/finish?order_id={order_id}", "unfinish_url": f"/payments/unfinish?order_id={order_id}", "error_url": f"/payments/error?order_id={order_id}"})


@router.post("/api/payments/create", tags=["Payments"])
async def api_create_payment(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid payment payload") from exc

    required = ["module", "booking_id", "booking_code", "customer", "gross_amount"]
    missing = [field for field in required if payload.get(field) in (None, "")]
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing fields: {', '.join(missing)}")

    try:
        payment = await create_payment_for_booking(module=str(payload.get("module")), booking_id=str(payload.get("booking_id")), booking_code=str(payload.get("booking_code")), customer=payload.get("customer") or {}, gross_amount=payload.get("gross_amount"), item_details=payload.get("item_details") or [], booking_collection=payload.get("booking_collection") or "bookings", payment_mode=payload.get("payment_mode") or "full_payment", metadata=payload.get("metadata") or {}, enabled_payments=payload.get("enabled_payments") or None, selected_payment_method=payload.get("selected_payment_method") or payload.get("payment_method"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return JSONResponse({"ok": True, "payment": _serialize_payment(payment), "payment_code": payment.get("payment_code"), "payment_status_url": f"/payments/{payment.get('payment_code')}", "redirect_url": (payment.get("midtrans") or {}).get("redirect_url"), "snap_token": (payment.get("midtrans") or {}).get("snap_token"), "enabled_payments": payment.get("enabled_payments") or [], "selected_payment_method": payment.get("selected_payment_method")})


@router.post("/api/bookings/{booking_id}/ride-otp/test", tags=["Payments"])
async def create_booking_ride_otp_for_test(booking_id: str, request: Request):
    customer_user = get_current_customer_user_api(request)
    booking_oid, booking = await _get_booking_or_404(booking_id)
    if not _customer_owns_booking(booking, customer_user):
        raise HTTPException(status_code=404, detail="Booking not found")

    payment_status = str(booking.get("payment_status") or (booking.get("payment") or {}).get("status") or "").lower()
    if payment_status != "paid":
        raise HTTPException(status_code=409, detail="Ride OTP is available after payment is paid")

    ride_otp = await ensure_ride_otp_for_booking(booking_collection="bookings", booking_id=booking_oid)
    if not ride_otp:
        raise HTTPException(status_code=422, detail="Ride OTP is only available for airport transfer and private drop off")
    return JSONResponse({"ok": True, "booking_id": str(booking_oid), "booking_code": booking.get("booking_code"), "ride_otp": _json_safe(ride_otp)})


@router.post("/api/payments/midtrans/notification", tags=["Payments"])
async def midtrans_notification(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        logger.warning("Midtrans webhook rejected: invalid JSON from %s", request.client.host if request.client else "-")
        raise HTTPException(status_code=400, detail="Invalid Midtrans notification") from exc

    order_id = str(payload.get("order_id") or "")
    transaction_status = str(payload.get("transaction_status") or "")
    fraud_status = str(payload.get("fraud_status") or "")
    payment_type = str(payload.get("payment_type") or "")
    logger.info("Midtrans webhook received: order_id=%s transaction_status=%s fraud_status=%s payment_type=%s", order_id or "-", transaction_status or "-", fraud_status or "-", payment_type or "-")

    verified = midtrans_service.verify_notification_signature(payload)
    if not verified:
        logger.warning("Midtrans webhook rejected: invalid signature order_id=%s transaction_status=%s", order_id or "-", transaction_status or "-")
        raise HTTPException(status_code=403, detail="Invalid Midtrans signature")

    payment = await update_payment_from_midtrans_payload(payload, verified=verified)
    if not payment:
        logger.warning("Midtrans webhook rejected: payment not found order_id=%s", order_id or "-")
        raise HTTPException(status_code=404, detail="Payment not found")
    logger.info("Midtrans webhook applied: order_id=%s payment_code=%s payment_status=%s", order_id or "-", payment.get("payment_code") or "-", payment.get("status") or "-")
    return JSONResponse({"ok": True, "payment_status": payment.get("status")})


@router.post("/api/payments/midtrans/sync/{payment_code}", tags=["Payments"])
async def sync_midtrans_payment(payment_code: str):
    payment = await get_payment_by_code(payment_code)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    order_id = ((payment.get("midtrans") or {}).get("order_id") or "").strip()
    if not order_id:
        raise HTTPException(status_code=422, detail="Payment has no Midtrans order_id")
    payload = await midtrans_service.get_transaction_status(order_id)
    updated = await update_payment_from_midtrans_payload(payload, verified=True)
    return JSONResponse({"ok": True, "payment": _serialize_payment(updated)})


@router.get("/api/payments/redirect/{payment_code}", tags=["Payments"])
async def redirect_to_payment(payment_code: str):
    payment = await get_payment_by_code(payment_code)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    redirect_url = (payment.get("midtrans") or {}).get("redirect_url")
    if not redirect_url:
        return RedirectResponse(url=f"/payments/{payment_code}")
    return RedirectResponse(url=redirect_url)
