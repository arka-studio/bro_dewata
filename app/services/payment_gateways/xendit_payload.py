from __future__ import annotations

from typing import Any

from app.services.payment_gateways.base import PaymentGatewayContext


def build_xendit_request_payload(
    context: PaymentGatewayContext,
    *,
    payment_code: str,
    amount: int,
    channel_code: str,
) -> dict[str, Any]:
    return {
        "reference_id": payment_code,
        "type": "PAY",
        "request_amount": amount,
        "channel_code": channel_code,
    }
