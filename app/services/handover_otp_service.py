from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import settings

DEFAULT_OTP_TTL_HOURS = 24
DEFAULT_MAX_ATTEMPTS = 5


@dataclass(frozen=True)
class OtpVerificationResult:
    verified: bool
    reason: str
    set_values: dict[str, Any]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _otp_secret() -> bytes:
    return str(settings.SECRET_KEY or "bro-dewata-change-me").encode("utf-8")


def _otp_hash(otp: str) -> str:
    clean_otp = str(otp or "").strip()
    return hmac.new(_otp_secret(), clean_otp.encode("utf-8"), hashlib.sha256).hexdigest()


def _as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def generate_ride_otp(
    existing_fulfillment: dict[str, Any] | None = None,
    *,
    ttl_hours: int = DEFAULT_OTP_TTL_HOURS,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    expose_code: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Generate a one-time ride/handover OTP and return the OTP plus fulfillment payload.

    By default the plain OTP is not persisted. Use expose_code=True only for customer-visible
    handover flows where the customer must be able to reopen the booking detail and read the code.
    """
    otp = f"{secrets.randbelow(1_000_000):06d}"
    now = now_utc()
    fulfillment = dict(existing_fulfillment or {})
    handover_otp = {
        "hash": _otp_hash(otp),
        "last_digits": otp[-2:],
        "status": "active",
        "generated_at": now,
        "expires_at": now + timedelta(hours=ttl_hours),
        "verified_at": None,
        "verified_by": None,
        "attempt_count": 0,
        "max_attempts": max_attempts,
    }
    if expose_code:
        handover_otp["display_code"] = otp
        handover_otp["display_code_visible_to"] = "customer"

    fulfillment.update(
        {
            "type": "rental_handover",
            "status": "awaiting_handover",
            "handover_otp": handover_otp,
            "handover": fulfillment.get("handover") or {
                "delivered_by": None,
                "delivered_at": None,
                "notes": None,
                "location": None,
            },
        }
    )
    return otp, fulfillment


def verify_ride_otp(
    booking: dict[str, Any],
    otp: str,
    *,
    verified_by: str | None = None,
) -> OtpVerificationResult:
    fulfillment = booking.get("fulfillment") or {}
    otp_doc = fulfillment.get("handover_otp") or {}
    now = now_utc()

    base_set: dict[str, Any] = {
        "fulfillment.handover_otp.last_attempt_at": now,
        "updated_at": now,
    }

    expected_hash = str(otp_doc.get("hash") or "")
    if not expected_hash:
        return OtpVerificationResult(False, "otp_not_generated", base_set)

    attempt_count = int(otp_doc.get("attempt_count") or 0)
    max_attempts = int(otp_doc.get("max_attempts") or DEFAULT_MAX_ATTEMPTS)
    if attempt_count >= max_attempts:
        base_set["fulfillment.handover_otp.locked_at"] = now
        base_set["fulfillment.handover_otp.status"] = "locked"
        return OtpVerificationResult(False, "max_attempts_exceeded", base_set)

    expires_at = _as_datetime(otp_doc.get("expires_at"))
    if expires_at and expires_at < now:
        base_set["fulfillment.status"] = "handover_otp_expired"
        base_set["fulfillment.handover_otp.expired_at"] = now
        base_set["fulfillment.handover_otp.status"] = "expired"
        return OtpVerificationResult(False, "otp_expired", base_set)

    new_attempt_count = attempt_count + 1
    base_set["fulfillment.handover_otp.attempt_count"] = new_attempt_count

    clean_otp = str(otp or "").strip()
    candidate_hash = _otp_hash(clean_otp)
    if not hmac.compare_digest(candidate_hash, expected_hash):
        if new_attempt_count >= max_attempts:
            base_set["fulfillment.handover_otp.locked_at"] = now
            base_set["fulfillment.handover_otp.status"] = "locked"
        return OtpVerificationResult(False, "invalid_otp", base_set)

    base_set.update(
        {
            "fulfillment.status": "handover_verified",
            "fulfillment.handover_otp.status": "verified",
            "fulfillment.handover_otp.verified_at": now,
            "fulfillment.handover_otp.verified_by": verified_by or "admin",
            "fulfillment.handover_otp.display_code": None,
            "fulfillment.handover.delivered_at": now,
            "fulfillment.handover.delivered_by": verified_by or "admin",
            "status": "rental_active",
        }
    )
    return OtpVerificationResult(True, "verified", base_set)
