from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.core.database import get_collection


CUSTOMER_PREFILL_KEYS = ("full_name", "email", "whatsapp", "phone", "country")


def normalize_whatsapp(value: str | None) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    cleaned = raw.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if cleaned.startswith("+"):
        return cleaned
    if cleaned.startswith("0"):
        return "+62" + cleaned[1:]
    if cleaned.startswith("62"):
        return "+" + cleaned
    if cleaned.isdigit():
        return "+" + cleaned
    return cleaned


def customer_profile_query(customer_user: dict | None) -> dict | None:
    if not customer_user:
        return None

    sub = str(customer_user.get("sub") or "").strip()
    email = str(customer_user.get("email") or "").strip().lower()
    ors: list[dict[str, Any]] = []

    if sub:
        ors.extend(
            [
                {"firebase_uid": sub},
                {"google_sub": sub},
                {"auth_providers.google.sub": sub},
            ]
        )
    if email:
        ors.append({"email": email})

    if not ors:
        return None
    return {"$or": ors}


async def load_customer_profile(customer_user: dict | None) -> dict:
    query = customer_profile_query(customer_user)
    if not query:
        return {}
    try:
        return await get_collection("users").find_one(query) or {}
    except Exception:
        return {}


def customer_prefill(customer_user: dict | None, profile: dict | None = None) -> dict:
    profile = profile or {}
    customer_user = customer_user or {}
    whatsapp = normalize_whatsapp(profile.get("whatsapp") or profile.get("phone") or customer_user.get("whatsapp") or "")
    return {
        "full_name": str(profile.get("full_name") or customer_user.get("name") or "").strip(),
        "email": str(profile.get("email") or customer_user.get("email") or "").strip(),
        "whatsapp": whatsapp,
        "phone": whatsapp,
        "country": str(profile.get("country") or customer_user.get("country") or "").strip(),
    }


def apply_customer_prefill(customer: dict | None, prefill: dict | None) -> dict:
    customer = dict(customer or {})
    prefill = prefill or {}
    customer["full_name"] = str(customer.get("full_name") or customer.get("name") or prefill.get("full_name") or "").strip()
    customer["email"] = str(customer.get("email") or prefill.get("email") or "").strip()
    customer["whatsapp"] = normalize_whatsapp(customer.get("whatsapp") or customer.get("phone") or prefill.get("whatsapp") or "")
    customer["phone"] = customer.get("phone") or customer.get("whatsapp")
    customer["country"] = str(customer.get("country") or prefill.get("country") or "").strip()
    return customer


def customer_snapshot(customer_user: dict | None, customer: dict | None, prefill: dict | None = None) -> dict:
    customer = apply_customer_prefill(customer, prefill)
    customer_user = customer_user or {}
    return {
        "customer_uid": customer_user.get("sub"),
        "customer_name": customer.get("full_name") or None,
        "customer_email": customer.get("email") or customer_user.get("email"),
        "customer_whatsapp": customer.get("whatsapp") or None,
        "customer": {
            "uid": customer_user.get("sub"),
            "full_name": customer.get("full_name") or None,
            "email": customer.get("email") or customer_user.get("email"),
            "whatsapp": customer.get("whatsapp") or None,
            "country": customer.get("country") or None,
        },
    }


async def update_customer_profile(customer_user: dict | None, payload: dict | None) -> dict:
    payload = payload or {}
    query = customer_profile_query(customer_user)
    if not query:
        return {}

    customer_user = customer_user or {}
    sub = str(customer_user.get("sub") or "").strip()
    email = str(customer_user.get("email") or payload.get("email") or "").strip().lower()
    now = datetime.now(timezone.utc)

    full_name = str(payload.get("full_name") or payload.get("name") or "").strip()
    whatsapp = normalize_whatsapp(payload.get("whatsapp") or payload.get("phone"))
    country = str(payload.get("country") or "").strip()

    set_values: dict[str, Any] = {"updated_at": now}
    if full_name:
        set_values["full_name"] = full_name[:120]
    if whatsapp:
        set_values["whatsapp"] = whatsapp[:32]
        set_values["phone"] = whatsapp[:32]
    if country:
        set_values["country"] = country[:80]

    set_on_insert: dict[str, Any] = {
        "created_at": now,
        "role": "user",
        "is_active": True,
    }
    if email:
        set_on_insert["email"] = email
    if sub:
        set_on_insert["firebase_uid"] = sub

    await get_collection("users").update_one(
        query,
        {"$set": set_values, "$setOnInsert": set_on_insert},
        upsert=True,
    )
    return await load_customer_profile(customer_user)
