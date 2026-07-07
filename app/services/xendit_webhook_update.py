from __future__ import annotations

from typing import Any

from app.services.payment_service import now_utc


def base_notification(payload: dict[str, Any], event: str, fingerprint: str) -> dict[str, Any]:
    return {
        "received_at": now_utc(),
        "verified": True,
        "event": event,
        "fingerprint": fingerprint,
        "payload": payload,
    }
