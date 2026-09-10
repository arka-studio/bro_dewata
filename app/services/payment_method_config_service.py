from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from app.core.database import get_collection

PAYMENT_METHOD_COLLECTION = "payment_methods"
SUPPORTED_GATEWAYS = {"midtrans", "xendit", "doku"}

# Customer-facing DOKU methods use JOKUL Checkout. SNAP remains available in the
# adapter for rollback/future direct integrations, but is no longer the default
# route for the supported checkout methods.
DOKU_METHOD_DEFAULTS: dict[str, dict[str, str]] = {
    "gopay": {"integration_mode": "checkout", "channel": "QRIS"},
    "ovo_qris": {"integration_mode": "checkout", "channel": "QRIS"},
    "dana_qris": {"integration_mode": "checkout", "channel": "QRIS"},
    "shopeepay": {"integration_mode": "checkout", "channel": "QRIS"},
    "qris": {"integration_mode": "checkout", "channel": "QRIS"},
    "bca_va": {"integration_mode": "checkout", "channel": "VIRTUAL_ACCOUNT_BCA"},
    "bni_va": {"integration_mode": "checkout", "channel": "VIRTUAL_ACCOUNT_BNI"},
    "bri_va": {"integration_mode": "checkout", "channel": "VIRTUAL_ACCOUNT_BRI"},
    "mandiri_va": {"integration_mode": "checkout", "channel": "VIRTUAL_ACCOUNT_BANK_MANDIRI"},
    "permata_va": {"integration_mode": "checkout", "channel": "VIRTUAL_ACCOUNT_BANK_PERMATA"},
    "credit_card": {"integration_mode": "checkout", "channel": "CREDIT_CARD"},
}

DEFAULT_GROUPS: list[dict[str, Any]] = [
    {
        "id": "ewallet",
        "label": "E-Wallet & QRIS",
        "description": "Pay with e-wallets or QRIS-supported apps.",
        "icon": "account_balance_wallet",
        "methods": [
            ("gopay", "GoPay via QRIS", "E-Wallet via QRIS", "Pay with GoPay by scanning QRIS.", ["gopay"], "GoPay", "gopay", "GOPAY"),
            ("ovo_qris", "OVO via QRIS", "E-Wallet via QRIS", "Use OVO by scanning QRIS.", ["other_qris"], "OVO", "ovo", "QRIS"),
            ("dana_qris", "DANA via QRIS", "E-Wallet via QRIS", "Use DANA by scanning QRIS.", ["other_qris"], "DANA", "dana", "QRIS"),
            ("shopeepay", "ShopeePay via QRIS", "E-Wallet via QRIS", "Use ShopeePay by scanning QRIS.", ["shopeepay"], "ShopeePay", "shopeepay", "QRIS"),
            ("qris", "QRIS", "QR Payment", "Scan QRIS from supported apps.", ["other_qris"], "QRIS", "qris", "QRIS"),
        ],
    },
    {
        "id": "virtual_account",
        "label": "Virtual Account",
        "description": "Pay from mobile banking, internet banking, or ATM transfer.",
        "icon": "account_balance",
        "methods": [
            ("bca_va", "BCA Virtual Account", "Bank Transfer", "Pay using BCA VA.", ["bca_va"], "BCA", "bca", "BCA_VIRTUAL_ACCOUNT"),
            ("bni_va", "BNI Virtual Account", "Bank Transfer", "Pay using BNI VA.", ["bni_va"], "BNI", "bni", "BNI_VIRTUAL_ACCOUNT"),
            ("bri_va", "BRI Virtual Account", "Bank Transfer", "Pay using BRI VA.", ["bri_va"], "BRI", "bri", "BRI_VIRTUAL_ACCOUNT"),
            ("mandiri_va", "Mandiri Virtual Account", "Bank Transfer", "Pay using Mandiri VA.", ["echannel"], "Mandiri", "mandiri", "MANDIRI_VIRTUAL_ACCOUNT"),
        ],
    },
    {
        "id": "card",
        "label": "Kartu Kredit/Debit",
        "description": "Pay securely by card.",
        "icon": "credit_card",
        "methods": [
            ("credit_card", "Credit/Debit Card", "Card", "Pay securely on DOKU Checkout.", ["credit_card"], "VISA MC JCB", "card", "CARDS"),
        ],
    },
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _collection():
    return get_collection(PAYMENT_METHOD_COLLECTION)


def clean_list(value: Any) -> list[str]:
    raw = value.split(",") if isinstance(value, str) else list(value or [])
    result: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item or "").strip()
        if text and text not in seen:
            result.append(text)
            seen.add(text)
    return result


def clean_gateway(value: Any) -> str:
    gateway = str(value or "midtrans").strip().lower()
    return gateway if gateway in SUPPORTED_GATEWAYS else "midtrans"


def doku_defaults(method_id: str) -> dict[str, str]:
    return dict(DOKU_METHOD_DEFAULTS.get(str(method_id or "").strip()) or {})


def default_payment_method_docs() -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    priority = 10
    for group_order, group in enumerate(DEFAULT_GROUPS, start=1):
        for method in group["methods"]:
            method_id, label, category, description, enabled_payments, logo_label, logo_class, xendit_channel = method
            docs.append(
                {
                    "method_id": method_id,
                    "label": label,
                    "group_id": group["id"],
                    "group_label": group["label"],
                    "group_description": group["description"],
                    "group_icon": group["icon"],
                    "group_order": group_order,
                    "category": category,
                    "description": description,
                    "badge": logo_label,
                    "logo_label": logo_label,
                    "logo_class": logo_class,
                    "is_enabled": True,
                    "gateway": "doku",
                    "priority": priority,
                    "enabled_payments": enabled_payments,
                    "midtrans": {"enabled_payments": enabled_payments},
                    "xendit": {"channel_code": xendit_channel},
                    "doku": {**doku_defaults(method_id), "partner_service_id": "", "customer_no_prefix": ""},
                    "created_at": _now(),
                    "updated_at": _now(),
                }
            )
            priority += 10
    return docs


async def initialize_payment_method_indexes() -> None:
    collection = _collection()
    await collection.create_index("method_id", unique=True)
    await collection.create_index([("is_enabled", 1), ("priority", 1)])
    await collection.create_index("gateway")
    await collection.create_index("group_id")


async def seed_default_payment_methods() -> int:
    await initialize_payment_method_indexes()
    created = 0
    for doc in default_payment_method_docs():
        result = await _collection().update_one(
            {"method_id": doc["method_id"]},
            {"$setOnInsert": doc},
            upsert=True,
        )
        if result.upserted_id is not None:
            created += 1
    return created


async def route_all_payment_methods_to_doku() -> int:
    await seed_default_payment_methods()
    changed = 0
    for method_id, config in DOKU_METHOD_DEFAULTS.items():
        result = await _collection().update_one(
            {"method_id": method_id},
            {
                "$set": {
                    "gateway": "doku",
                    "doku.integration_mode": config["integration_mode"],
                    "doku.channel": config["channel"],
                    "updated_at": _now(),
                }
            },
        )
        changed += int(result.modified_count)
    return changed


def normalize_payment_method_doc(doc: dict[str, Any]) -> dict[str, Any]:
    item = deepcopy(doc)
    item.pop("_id", None)
    method_id = str(item.get("method_id") or item.get("id") or "").strip()
    midtrans = item.get("midtrans") or {}
    xendit = item.get("xendit") or {}
    doku = {**doku_defaults(method_id), **(item.get("doku") or {})}
    enabled_payments = clean_list(midtrans.get("enabled_payments") or item.get("enabled_payments"))
    item.update(
        {
            "id": method_id,
            "method_id": method_id,
            "gateway": clean_gateway(item.get("gateway")),
            "is_enabled": bool(item.get("is_enabled", True)),
            "priority": int(item.get("priority") or 999),
            "enabled_payments": enabled_payments,
            "midtrans": {**midtrans, "enabled_payments": enabled_payments},
            "xendit": xendit,
            "xendit_channel_code": str(xendit.get("channel_code") or "").strip(),
            "doku": doku,
            "doku_integration_mode": str(doku.get("integration_mode") or "").strip(),
            "doku_channel": str(doku.get("channel") or "").strip(),
            "doku_partner_service_id": str(doku.get("partner_service_id") or "").strip(),
            "doku_customer_no_prefix": str(doku.get("customer_no_prefix") or "").strip(),
        }
    )
    return item


async def _find_methods(query: dict[str, Any]) -> list[dict[str, Any]]:
    await seed_default_payment_methods()
    docs = await _collection().find(query).sort([("group_order", 1), ("priority", 1), ("label", 1)]).to_list(length=500)
    return [normalize_payment_method_doc(doc) for doc in docs]


async def get_all_payment_methods() -> list[dict[str, Any]]:
    return await _find_methods({})


async def get_active_payment_methods() -> list[dict[str, Any]]:
    return await _find_methods({"is_enabled": True})


async def get_payment_method(method_id: str, *, active_only: bool = False) -> dict[str, Any] | None:
    await seed_default_payment_methods()
    query: dict[str, Any] = {"method_id": str(method_id or "").strip()}
    if active_only:
        query["is_enabled"] = True
    doc = await _collection().find_one(query)
    return normalize_payment_method_doc(doc) if doc else None


async def get_active_payment_method_map() -> dict[str, dict[str, Any]]:
    return {item["method_id"]: item for item in await get_active_payment_methods()}


async def get_active_payment_method_groups() -> list[dict[str, Any]]:
    groups_by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for method in await get_active_payment_methods():
        group_id = str(method.get("group_id") or "other")
        if group_id not in groups_by_id:
            groups_by_id[group_id] = {
                "id": group_id,
                "label": method.get("group_label") or group_id.replace("_", " ").title(),
                "description": method.get("group_description") or "",
                "icon": method.get("group_icon") or "payments",
                "methods": [],
            }
            order.append(group_id)
        groups_by_id[group_id]["methods"].append(
            {
                "id": method["method_id"],
                "label": method.get("label") or method["method_id"],
                "category": method.get("category") or "",
                "description": method.get("description") or "",
                "enabled_payments": method.get("enabled_payments") or [],
                "badge": method.get("badge") or method.get("label") or method["method_id"],
                "logo_label": method.get("logo_label") or method.get("label") or method["method_id"],
                "logo_class": method.get("logo_class") or "",
                "gateway": method.get("gateway") or "midtrans",
            }
        )
    return [groups_by_id[group_id] for group_id in order]


async def update_payment_method_config(method_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    await seed_default_payment_methods()
    set_values: dict[str, Any] = {"updated_at": _now()}
    for key in ["label", "category", "description", "badge", "logo_label", "logo_class"]:
        if key in updates:
            set_values[key] = str(updates.get(key) or "").strip()
    if "is_enabled" in updates:
        set_values["is_enabled"] = bool(updates["is_enabled"])
    if "gateway" in updates:
        set_values["gateway"] = clean_gateway(updates.get("gateway"))
    if "priority" in updates:
        try:
            set_values["priority"] = int(updates.get("priority") or 999)
        except (TypeError, ValueError):
            set_values["priority"] = 999
    if "enabled_payments" in updates:
        enabled_payments = clean_list(updates.get("enabled_payments"))
        set_values["enabled_payments"] = enabled_payments
        set_values["midtrans.enabled_payments"] = enabled_payments
    if "xendit_channel_code" in updates:
        set_values["xendit.channel_code"] = str(updates.get("xendit_channel_code") or "").strip()
    if "doku_integration_mode" in updates:
        set_values["doku.integration_mode"] = str(updates.get("doku_integration_mode") or "").strip().lower()
    if "doku_channel" in updates:
        set_values["doku.channel"] = str(updates.get("doku_channel") or "").strip().upper()
    if "doku_partner_service_id" in updates:
        set_values["doku.partner_service_id"] = str(updates.get("doku_partner_service_id") or "").strip()
    if "doku_customer_no_prefix" in updates:
        set_values["doku.customer_no_prefix"] = str(updates.get("doku_customer_no_prefix") or "").strip()
    await _collection().update_one({"method_id": str(method_id or "").strip()}, {"$set": set_values})
    return await get_payment_method(method_id)


async def toggle_payment_method(method_id: str) -> dict[str, Any] | None:
    method = await get_payment_method(method_id)
    if not method:
        return None
    return await update_payment_method_config(method_id, {"is_enabled": not method.get("is_enabled", True)})
