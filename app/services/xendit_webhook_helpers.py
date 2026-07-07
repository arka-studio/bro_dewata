from __future__ import annotations

from typing import Any

from app.services.xendit_service import xendit_service

SUPPORTED_XENDIT_EVENTS = {
    "payment.capture",
    "payment.failure",
    "payment.expiry",
    "payment.authorization",
    "payment_request.expiry",
}


def webhook_event_name(payload: dict[str, Any]) -> str:
    for key in ("event", "event_type"):
        value = str(payload.get(key) or "").strip().lower()
        if value:
            return value
    value = str(payload.get("type") or "").strip().lower()
    return value if "." in value else ""


def webhook_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else payload


def map_webhook_status(event: str, data: dict[str, Any]) -> str | None:
    event_statuses = {
        "payment.capture": "paid",
        "payment.failure": "failed",
        "payment.expiry": "expired",
        "payment_request.expiry": "expired",
        "payment.authorization": "payment_review",
    }
    if event in event_statuses:
        return event_statuses[event]
    return xendit_service.map_payment_status(data) if data.get("status") else None


def effective_status(current: str, incoming: str | None) -> str:
    if not incoming:
        return current or "pending"
    if current == "paid" and incoming != "paid":
        return "paid"
    if current in {"failed", "expired", "cancelled"} and incoming in {"pending", "payment_review"}:
        return current
    return incoming
