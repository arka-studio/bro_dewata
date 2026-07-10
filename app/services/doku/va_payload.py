from __future__ import annotations

from typing import Any


def normalize_create_va_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove open/variable amount limits from a closed-amount VA request."""
    if str(payload.get("virtualAccountTrxType") or "").strip().upper() != "C":
        return payload

    additional_info = payload.get("additionalInfo")
    if isinstance(additional_info, dict):
        additional_info.pop("virtualAccountConfig", None)
    return payload
