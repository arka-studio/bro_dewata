from __future__ import annotations

import re
from typing import Any

LOCAL_PROFILE = "local"
INTERNATIONAL_PROFILE = "international"


def normalize_country(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text in {"INDONESIA", "ID", "IDN"}:
        return "ID"
    return text


def normalize_whatsapp(value: Any) -> str:
    """Return digits-only WhatsApp number with international prefix preserved."""
    text = str(value or "").strip()
    if not text:
        return ""
    digits = re.sub(r"\D+", "", text)
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    return digits


def whatsapp_country_code(value: Any) -> str:
    digits = normalize_whatsapp(value)
    if not digits:
        return ""
    known_codes = (
        "971", "886", "852", "966", "974", "972", "995", "998",
        "880", "977", "975", "976", "673", "679", "685",
        "61", "65", "62", "63", "64", "60", "66", "81", "82", "86",
        "49", "33", "31", "91", "7", "1", "39", "34", "41", "55",
    )
    for code in sorted(set(known_codes), key=len, reverse=True):
        if digits.startswith(code):
            return code
    return digits[:3]


def classify_payment_profile(country: Any, whatsapp: Any) -> dict[str, str]:
    normalized_country = normalize_country(country)
    normalized_whatsapp = normalize_whatsapp(whatsapp)
    phone_code = whatsapp_country_code(normalized_whatsapp)
    profile = (
        LOCAL_PROFILE
        if normalized_country == "ID" and phone_code == "62"
        else INTERNATIONAL_PROFILE
    )
    return {
        "profile": profile,
        "source": "country_and_whatsapp",
        "country": normalized_country,
        "whatsapp_country_code": phone_code,
    }


def payment_profile_for_booking(booking: dict[str, Any]) -> dict[str, str]:
    stored_profile = str(booking.get("payment_profile") or "").strip().lower()
    if stored_profile in {LOCAL_PROFILE, INTERNATIONAL_PROFILE}:
        return {
            "profile": stored_profile,
            "source": str(booking.get("payment_profile_source") or "country_and_whatsapp"),
            "country": str(booking.get("payment_country") or ""),
            "whatsapp_country_code": str(booking.get("whatsapp_country_code") or ""),
        }

    customer = booking.get("customer") or {}
    country = (
        booking.get("customer_country")
        or customer.get("country")
        or booking.get("country")
    )
    whatsapp = (
        booking.get("customer_whatsapp")
        or customer.get("whatsapp")
        or booking.get("whatsapp")
        or booking.get("customer_phone")
    )
    return classify_payment_profile(country, whatsapp)


def allowed_payment_method_ids(profile: str) -> set[str]:
    if profile == LOCAL_PROFILE:
        return {
            "gopay",
            "ovo_qris",
            "dana_qris",
            "shopeepay",
            "qris",
            "bca_va",
            "bni_va",
            "bri_va",
            "mandiri_va",
            "credit_card",
        }
    return {"credit_card"}


def is_payment_method_allowed(profile: str, method_id: str) -> bool:
    return str(method_id or "").strip() in allowed_payment_method_ids(profile)
