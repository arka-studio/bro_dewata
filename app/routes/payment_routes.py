from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_products
from app.services.midtrans_service import midtrans_service
from app.services.payment_service import (
    create_payment_for_booking,
    get_payment_by_code,
    get_payment_by_order_id,
    now_utc,
    update_payment_from_midtrans_payload,
)

router = admin_products.router

templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


PAYMENT_METHOD_GROUPS: list[dict[str, Any]] = [
    {
        "id": "ewallet",
        "label": "E-Wallet & QRIS",
        "description": "Pay with GoPay, OVO, DANA, ShopeePay, or QRIS-enabled wallet apps.",
        "icon": "account_balance_wallet",
        "methods": [
            {
                "id": "gopay",
                "label": "GoPay",
                "category": "E-Wallet",
                "description": "Continue securely with GoPay.",
                "enabled_payments": ["gopay"],
                "badge": "GoPay",
                "logo_label": "gopay",
                "logo_class": "gopay",
            },
            {
                "id": "ovo_qris",
                "label": "OVO",
                "category": "E-Wallet via QRIS",
                "description": "Use OVO by scanning the secure QRIS payment code.",
                "enabled_payments": ["other_qris"],
                "badge": "OVO",
                "logo_label": "OVO",
                "logo_class": "ovo",
            },
            {
                "id": "dana_qris",
                "label": "DANA",
                "category": "E-Wallet via QRIS",
                "description": "Use DANA by scanning the secure QRIS payment code.",
                "enabled_payments": ["other_qris"],
                "badge": "DANA",
                "logo_label": "DANA",
                "logo_class": "dana",
            },
            {
                "id": "shopeepay",
                "label": "ShopeePay",
                "category": "E-Wallet",
                "description": "Continue through the ShopeePay payment flow.",
                "enabled_payments": ["shopeepay"],
                "badge": "ShopeePay",
                "logo_label": "ShopeePay",
                "logo_class": "shopeepay",
            },
            {
                "id": "qris",
                "label": "QRIS",
                "category": "QR Payment",
                "description": "Scan QRIS from supported banking or e-wallet apps.",
                "enabled_payments": ["other_qris"],
                "badge": "QRIS",
                "logo_label": "QRIS",
                "logo_class": "qris",
            },
        ],
    },
    {
        "id": "virtual_account",
        "label": "Virtual Account",
        "description": "Pay from mobile banking, internet banking, or ATM transfer.",
        "icon": "account_balance",
        "methods": [
            {
                "id": "bca_va",
                "label": "BCA Virtual Account",
                "category": "Bank Transfer",
                "description": "Pay using BCA mobile banking, internet banking, or ATM transfer.",
                "enabled_payments": ["bca_va"],
                "badge": "BCA",
                "logo_label": "BCA",
                "logo_class": "bca",
            },
            {
                "id": "bni_va",
                "label": "BNI Virtual Account",
                "category": "Bank Transfer",
                "description": "Pay using BNI mobile banking, internet banking, or ATM transfer.",
                "enabled_payments": ["bni_va"],
                "badge": "BNI",
                "logo_label": "BNI",
                "logo_class": "bni",
            },
            {
                "id": "bri_va",
                "label": "BRI Virtual Account",
                "category": "Bank Transfer",
                "description": "Pay using BRI mobile banking, internet banking, or ATM transfer.",
                "enabled_payments": ["bri_va"],
                "badge": "BRI",
                "logo_label": "BRI",
                "logo_class": "bri",
            },
            {
                "id": "permata_va",
                "label": "Permata Virtual Account",
                "category": "Bank Transfer",
                "description": "Pay using Permata VA through bank transfer channels.",
                "enabled_payments": ["permata_va"],
                "badge": "Permata",
                "logo_label": "Permata",
                "logo_class": "permata",
            },
        ],
    },
    {
        "id": "card",
        "label": "Kartu Kredit/Debit",
        "description": "Pay securely by card with Visa, Mastercard, JCB, or supported networks.",
        "icon": "credit_card",
        "methods": [
            {
                "id": "credit_card",
                "label": "Credit Card",
                "category": "Card",
                "description": "Pay securely by Visa, Mastercard, JCB, or supported card networks.",
                "enabled_payments": ["credit_card"],
                "badge": "Card",
                "logo_label": "VISA MC JCB",
                "logo_class": "card",
            },
        ],
    },
]

PAYMENT_METHODS: dict[str, dict[str, Any]] = {
    method["id"]: method
    for group in PAYMENT_METHOD_GROUPS
    for method in group["methods"]
}

SERVICE_LABEL = {
    "airport_transfer": "Airport Transfer",
    "private_drop_off": "Private Drop Off",
}


def _json_safe(value: Any) -> Any:
    """Convert MongoDB/Python objects into JSON-serializable values."""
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


def _payment_amount(booking: dict[str, Any]) -> int:
    pricing = booking.get("pricing") or {}
    for key in ["total_estimate", "total", "final_amount", "amount"]:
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
    service_type = str(booking.get("service_type") or "transport")
    vehicle = booking.get("selected_vehicle") or {}
    service_label = _service_label(service_type)
    vehicle_label = vehicle.get("label") or vehicle.get("name") or "Private Vehicle"
    return [
        {
            "id": service_type[:50],
            "name": f"{service_label} - {vehicle_label}"[:50],
            "price": total_amount,
            "quantity": 1,
        }
    ]


def _booking_summary(booking: dict[str, Any]) -> dict[str, Any]:
    request_details = booking.get("request_details") or {}
    route = booking.get("route") or {}
    selected_vehicle = booking.get("selected_vehicle") or {}
    selected_stops = booking.get("selected_stops") or []

    pickup = (route.get("pickup") or {}).get("name") or request_details.get("pickup_name") or "Pickup"
    destination = (route.get("destination") or {}).get("name") or request_details.get("destination_name") or "Destination"

    return {
        "service": _service_label(booking.get("service_type")),
        "pickup": pickup,
        "destination": destination,
        "date": request_details.get("date") or "-",
        "time": request_details.get("time") or "-",
        "passengers": f"{request_details.get('adults') or 1} adults",
        "luggage": f"{request_details.get('luggage') or 0} bags",
        "vehicle": selected_vehicle.get("label") or selected_vehicle.get("name") or "Private Vehicle",
        "stops": ", ".join([stop.get("name", "Stop") for stop in selected_stops]) if selected_stops else "No extra stop",
    }


async def _get_booking_or_404(booking_id: str) -> tuple[ObjectId, dict[str, Any]]:
    booking_oid = _object_id_or_404(booking_id)
    booking = await get_collection("bookings").find_one({"_id": booking_oid})
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking_oid, booking
