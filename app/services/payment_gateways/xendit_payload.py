from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.services.payment_gateways.base import PaymentGatewayContext
from app.services.payment_service import public_base_url


def _channel_properties(
    context: PaymentGatewayContext,
    *,
    payment_code: str,
    channel_code: str,
) -> dict[str, Any]:
    if channel_code.endswith("_VIRTUAL_ACCOUNT"):
        customer = context.customer or {}
        display_name = str(customer.get("full_name") or customer.get("name") or "Bro Dewata Customer").strip()
        return {"display_name": display_name[:100]}

    if channel_code == "QRIS":
        return {}

    base_url = public_base_url()
    status_url = f"{base_url}/payments/{payment_code}"
    return {
        "success_return_url": status_url,
        "failure_return_url": status_url,
    }


def build_xendit_request_payload(
    context: PaymentGatewayContext,
    *,
    payment_code: str,
    amount: int,
    channel_code: str,
) -> dict[str, Any]:
    module = str(context.module or "booking").replace("_", " ").title()
    description = f"Bro Dewata {module} {context.booking_code}".strip()
    payload: dict[str, Any] = {
        "reference_id": payment_code,
        "type": "PAY",
        "country": str(settings.XENDIT_COUNTRY or "ID").upper(),
        "currency": str(settings.XENDIT_CURRENCY or "IDR").upper(),
        "request_amount": amount,
        "capture_method": "AUTOMATIC",
        "channel_code": channel_code,
        "description": description[:255],
        "metadata": {
            "payment_code": payment_code,
            "booking_code": context.booking_code,
            "booking_id": str(context.booking_id),
            "selected_payment_method": context.selected_payment_method,
        },
    }
    properties = _channel_properties(
        context,
        payment_code=payment_code,
        channel_code=channel_code,
    )
    if properties:
        payload["channel_properties"] = properties
    return payload
