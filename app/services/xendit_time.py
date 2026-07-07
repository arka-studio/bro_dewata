from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def parse_xendit_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    text = str(value or "").strip()
    if not text:
        return None

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def payment_request_expiry(payload: dict) -> datetime | None:
    properties = payload.get("channel_properties") or {}
    return parse_xendit_datetime(payload.get("expires_at") or properties.get("expires_at"))
