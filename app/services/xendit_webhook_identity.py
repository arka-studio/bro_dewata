from __future__ import annotations

import hashlib
import json
from typing import Any

from app.services.xendit_webhook_helpers import webhook_data, webhook_event_name


def _first_text(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def payment_identifiers(payload: dict[str, Any]) -> dict[str, str]:
    data = webhook_data(payload)
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    nested = data.get("payment_request") if isinstance(data.get("payment_request"), dict) else {}
    event = webhook_event_name(payload)

    return {
        "payment_request_id": _first_text(
            data.get("payment_request_id"),
            nested.get("payment_request_id"),
            nested.get("id"),
            payload.get("payment_request_id"),
        ),
        "reference_id": _first_text(
            data.get("reference_id"),
            nested.get("reference_id"),
            payload.get("reference_id"),
            metadata.get("payment_code"),
        ),
        "payment_code": _first_text(
            metadata.get("payment_code"),
            data.get("payment_code"),
            payload.get("payment_code"),
        ),
        "payment_id": _first_text(
            data.get("payment_id"),
            data.get("id") if event.startswith("payment.") else "",
            payload.get("payment_id"),
        ),
    }


def webhook_fingerprint(raw_body: bytes, payload: dict[str, Any]) -> str:
    event = webhook_event_name(payload)
    data = webhook_data(payload)
    identifiers = payment_identifiers(payload)
    captures = data.get("captures") if isinstance(data.get("captures"), list) else []
    capture_id = ""
    for capture in captures:
        if isinstance(capture, dict) and capture.get("capture_id"):
            capture_id = str(capture.get("capture_id")).strip()
            break

    stable_id = _first_text(
        payload.get("id"),
        payload.get("webhook_id"),
        payload.get("event_id"),
        capture_id,
        identifiers["payment_id"],
        identifiers["payment_request_id"],
        identifiers["reference_id"],
    )
    if stable_id:
        return f"{event}:{stable_id}"[:240]

    canonical = raw_body or json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
