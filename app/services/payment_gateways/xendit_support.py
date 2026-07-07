from __future__ import annotations

from typing import Any

from app.services.payment_gateways.base import PaymentGatewayContext


def normalize_amount(value: int | float) -> int:
    try:
        amount = int(round(float(value)))
    except (TypeError, ValueError) as exc:
        raise ValueError("Payment amount is invalid") from exc
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero")
    return amount


def channel_code_from_context(context: PaymentGatewayContext) -> str:
    method_config: dict[str, Any] = context.method_config or {}
    xendit_config = method_config.get("xendit") or {}
    channel_code = str(xendit_config.get("channel_code") or method_config.get("xendit_channel_code") or "").strip().upper()
    if not channel_code:
        raise ValueError("Selected payment method has no Xendit channel_code")
    if channel_code == "CARDS":
        raise ValueError("Xendit Cards is not enabled in Phase 3A; keep Credit Card routed to Midtrans")
    return channel_code
