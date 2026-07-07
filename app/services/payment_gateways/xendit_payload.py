from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.services.payment_gateways.base import PaymentGatewayContext
from app.services.payment_service import public_base_url


def build_xendit_request_payload(
    context: PaymentGatewayContext,
    *,
    payment_code: str,
    amount: int,
    channel_code: str,
) -> dict[str, Any]:
    base_url = public_base_url()
    module = str(context.module or "booking").replace("_", " ").title()
    description = f"Bro Dewata {module} {context.booking_code}".strip()
    return {
        "reference_id": payment_code,
        "type": "PAY",
        "country": str(settings.XENDIT_COUNTRY or "ID").upper(),
        "currency": str(settings.XENDIT_CURRENCY or "IDR").upper(),
        "request_amount": amount,
        "capture_method": "AUTOMATIC",
        "channel_code": channel_code,
        "channel_properties": {
            "success_return_url": f"{base_url}/payments/{payment_code}",
            "failure_return_url": f"{base_url}/payments/{payment_code}",
        },
        "description": description[:255],
        "metadata": {
            "payment_code": payment_code,
            "booking_code": context.booking_code,
            "booking_id": str(context.booking_id),
            "selected_payment_method": context.selected_payment_method,
        },
    }
