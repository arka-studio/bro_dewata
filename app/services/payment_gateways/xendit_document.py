from __future__ import annotations

from datetime import timedelta
from typing import Any

from bson import ObjectId

from app.core.config import settings
from app.services.payment_gateways.base import PaymentGatewayContext
from app.services.payment_service import normalize_item_details, now_utc


def build_xendit_payment_document(
    context: PaymentGatewayContext,
    *,
    payment_code: str,
    amount: int,
    channel_code: str,
) -> dict[str, Any]:
    now = now_utc()
    booking_reference = ObjectId(context.booking_id) if ObjectId.is_valid(str(context.booking_id)) else str(context.booking_id)
    return {
        "payment_code": payment_code,
        "gateway": "xendit",
        "gateway_reference": None,
        "gateway_status": "creating",
        "gateway_mode": "production" if settings.XENDIT_IS_PRODUCTION else "sandbox",
        "provider": {"name": "xendit", "reference": None},
        "checkout_action": {"type": "none", "actions": []},
        "provider_payload": {},
        "source": {
            "type": "booking",
            "module": context.module,
            "collection": context.booking_collection,
            "id": booking_reference,
            "booking_code": context.booking_code,
        },
        "customer": context.customer,
        "currency": str(settings.XENDIT_CURRENCY or "IDR").upper(),
        "gross_amount": amount,
        "payable_amount": amount,
        "payment_mode": context.payment_mode,
        "item_details": normalize_item_details(context.item_details or [], amount),
        "selected_payment_method": context.selected_payment_method,
        "enabled_payments": [],
        "xendit": {
            "payment_request_id": None,
            "reference_id": payment_code,
            "channel_code": channel_code,
            "status": "CREATING",
            "actions": [],
            "raw_response": None,
            "raw_notifications": [],
        },
        "status": "pending",
        "metadata": {
            **(context.metadata or {}),
            "payment_gateway": "xendit",
            "payment_method_gateway": "xendit",
        },
        "expires_at": now + timedelta(hours=24),
        "paid_at": None,
        "created_at": now,
        "updated_at": now,
    }
