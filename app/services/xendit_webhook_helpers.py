from __future__ import annotations

from typing import Any

SUPPORTED_XENDIT_EVENTS = {
    "payment.capture",
    "payment.failure",
    "payment.expiry",
    "payment.authorization",
    "payment_request.expiry",
}


def webhook_event_name(payload: dict[str, Any]) -> str:
    value = str(payload.get("event") or payload.get("event_type") or "").strip().lower()
    return value
