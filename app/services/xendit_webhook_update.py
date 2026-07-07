from __future__ import annotations

from typing import Any

from app.services.payment_service import now_utc
from app.services.xendit_time import parse_xendit_datetime, payment_request_expiry
from app.services.xendit_webhook_helpers import effective_status, map_webhook_status, webhook_data
from app.services.xendit_webhook_identity import payment_identifiers


def base_notification(payload: dict[str, Any], event: str, fingerprint: str) -> dict[str, Any]:
    return {
        "received_at": now_utc(),
        "verified": True,
        "event": event,
        "fingerprint": fingerprint,
        "payload": payload,
    }


def _capture_matches_payment(payment: dict[str, Any], data: dict[str, Any]) -> bool:
    expected_amount = payment.get("payable_amount") or payment.get("gross_amount")
    received_amount = data.get("request_amount")
    expected_currency = str(payment.get("currency") or "IDR").upper()
    received_currency = str(data.get("currency") or "").upper()

    try:
        amount_matches = float(received_amount) == float(expected_amount)
    except (TypeError, ValueError):
        amount_matches = False
    return amount_matches and received_currency == expected_currency


def build_status_values(
    payment: dict[str, Any],
    payload: dict[str, Any],
    event: str,
) -> tuple[dict[str, Any], str, Any]:
    data = webhook_data(payload)
    current = str(payment.get("status") or "pending")
    incoming = map_webhook_status(event, data)
    capture_verified = True
    if event == "payment.capture":
        capture_verified = _capture_matches_payment(payment, data)
        if not capture_verified:
            incoming = "payment_review"

    status = effective_status(current, incoming)
    now = now_utc()
    paid_at = payment.get("paid_at")
    if status == "paid" and not paid_at:
        paid_at = parse_xendit_datetime(
            data.get("captured_at")
            or data.get("updated")
            or data.get("created")
            or payload.get("created")
        ) or now

    identifiers = payment_identifiers(payload)
    xendit = payment.get("xendit") or {}
    provider_status = str(data.get("status") or event).strip()
    values: dict[str, Any] = {
        "status": status,
        "gateway_status": status,
        "paid_at": paid_at,
        "updated_at": now,
        "xendit.status": provider_status,
        "xendit.payment_id": identifiers["payment_id"] or xendit.get("payment_id"),
        "xendit.last_event": event,
        "xendit.last_notification": payload,
        "xendit.last_notification_verified": True,
        "xendit.capture_verified": capture_verified,
        "provider_payload.status": provider_status,
    }

    expiry = payment_request_expiry(data)
    if expiry:
        values["expires_at"] = expiry
    return values, status, paid_at
