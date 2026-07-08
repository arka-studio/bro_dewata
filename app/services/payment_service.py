from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId

from app.core.config import settings
from app.core.database import get_collection
from app.services.driver_assignment_service import dispatch_paid_booking
from app.services.midtrans_service import midtrans_service
from app.services.rental_availability_service import confirm_booking_locks, release_booking_locks

PAID_STATUSES = {"paid"}
FINAL_FAILED_STATUSES = {"failed", "expired", "cancelled"}
RIDE_OTP_SERVICE_TYPES = {"airport_transfer", "private_drop_off"}
RIDE_OTP_LENGTH = 6


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def public_base_url() -> str:
    return (settings.BASE_URL or "").rstrip("/") or "http://127.0.0.1:8000"


def clean_phone(value: str | None) -> str:
    return str(value or "").replace("+", "").replace(" ", "").strip()


def normalize_enabled_payments(enabled_payments: list[str] | None) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for method in enabled_payments or []:
        value = str(method or "").strip()
        if not value or value in seen:
            continue
        normalized.append(value)
        seen.add(value)
    return normalized


def booking_supports_ride_otp(booking: dict[str, Any]) -> bool:
    service_type = str(booking.get("service_type") or booking.get("module") or "").strip()
    return service_type in RIDE_OTP_SERVICE_TYPES


def _new_ride_otp_code() -> str:
    max_value = 10 ** RIDE_OTP_LENGTH
    return f"{secrets.randbelow(max_value):0{RIDE_OTP_LENGTH}d}"


async def ensure_ride_otp_for_booking(
    *,
    booking_collection: str,
    booking_id: str | ObjectId,
) -> dict[str, Any] | None:
    if not ObjectId.is_valid(str(booking_id)):
        return None

    booking_oid = ObjectId(str(booking_id))
    collection = get_collection(booking_collection)
    booking = await collection.find_one({"_id": booking_oid})
    if not booking or not booking_supports_ride_otp(booking):
        return None

    existing_otp = booking.get("ride_otp") or {}
    existing_code = str(existing_otp.get("code") or "").strip()
    if existing_code:
        return existing_otp

    now = now_utc()
    ride_otp = {
        "code": _new_ride_otp_code(),
        "status": "active",
        "issued_at": now,
        "verified_at": None,
        "verified_by_driver_id": None,
        "attempts": 0,
    }

    await collection.update_one(
        {
            "_id": booking_oid,
            "$or": [
                {"ride_otp.code": {"$exists": False}},
                {"ride_otp.code": None},
                {"ride_otp.code": ""},
            ],
        },
        {"$set": {"ride_otp": ride_otp, "updated_at": now}},
    )

    refreshed = await collection.find_one({"_id": booking_oid}, {"ride_otp": 1})
    return (refreshed or {}).get("ride_otp")


async def generate_payment_code(now: datetime | None = None) -> str:
    now = now or now_utc()
    prefix = f"BD-PAY-{now.strftime('%Y%m%d')}"
    start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    count = await get_collection("payments").count_documents({"created_at": {"$gte": start}})
    return f"{prefix}-{count + 1:04d}"


def make_order_id(payment_code: str) -> str:
    return payment_code.replace("_", "-")


def normalize_item_details(item_details: list[dict[str, Any]], gross_amount: int) -> list[dict[str, Any]]:
    normalized = []
    running_total = 0
    for index, item in enumerate(item_details or [], start=1):
        price = midtrans_service.normalize_amount(item.get("price"))
        quantity = int(item.get("quantity") or 1)
        if price <= 0 or quantity <= 0:
            continue
        running_total += price * quantity
        normalized.append(
            {
                "id": str(item.get("id") or f"item-{index}")[:50],
                "price": price,
                "quantity": quantity,
                "name": str(item.get("name") or "Bro Dewata Service")[:50],
            }
        )

    if not normalized or running_total != gross_amount:
        return [{"id": "bro-dewata-service", "price": gross_amount, "quantity": 1, "name": "Bro Dewata Service"}]
    return normalized


def midtrans_customer(customer: dict[str, Any]) -> dict[str, str]:
    full_name = str(customer.get("full_name") or customer.get("name") or "Bro Dewata Customer").strip()
    parts = full_name.split(" ", 1)
    return {
        "first_name": parts[0][:50] if parts else "Customer",
        "last_name": parts[1][:50] if len(parts) > 1 else "",
        "email": str(customer.get("email") or "").strip(),
        "phone": clean_phone(customer.get("phone") or customer.get("whatsapp")),
    }


MIDTRANS_CORE_METHODS: dict[str, dict[str, Any]] = {
    "bca_va": {"payment_type": "bank_transfer", "bank": "bca"},
    "bni_va": {"payment_type": "bank_transfer", "bank": "bni"},
    "bri_va": {"payment_type": "bank_transfer", "bank": "bri"},
    "mandiri_va": {"payment_type": "echannel"},
    "gopay": {"payment_type": "gopay"},
    "qris": {"payment_type": "gopay"},
    "ovo_qris": {"payment_type": "gopay"},
    "dana_qris": {"payment_type": "gopay"},
    "shopeepay": {"payment_type": "gopay"},
}


def midtrans_core_supported(method_id: str | None) -> bool:
    return str(method_id or "").strip() in MIDTRANS_CORE_METHODS


def _core_charge_payload(
    *,
    method_id: str,
    order_id: str,
    amount: int,
    customer: dict[str, Any],
    items: list[dict[str, Any]],
    base_url: str,
) -> dict[str, Any]:
    config = MIDTRANS_CORE_METHODS[method_id]
    payment_type = config["payment_type"]
    payload: dict[str, Any] = {
        "payment_type": payment_type,
        "transaction_details": {"order_id": order_id, "gross_amount": amount},
        "customer_details": midtrans_customer(customer),
        "item_details": items,
        "custom_expiry": {"unit": "hour", "expiry_duration": 24},
    }

    if payment_type == "bank_transfer":
        payload["bank_transfer"] = {"bank": config["bank"]}
    elif payment_type == "echannel":
        payload["echannel"] = {"bill_info1": "Payment:", "bill_info2": "Bro Dewata"}
    elif payment_type == "gopay":
        payload["gopay"] = {
            "enable_callback": True,
            "callback_url": f"{base_url}/payments/finish?order_id={order_id}",
        }
    return payload


def _core_action_url(response: dict[str, Any], name: str) -> str:
    for action in response.get("actions") or []:
        if action.get("name") == name and action.get("url"):
            return str(action["url"])
    return ""


def _checkout_action_from_core(method_id: str, method_label: str, response: dict[str, Any]) -> dict[str, Any]:
    payment_type = str(response.get("payment_type") or "")
    if payment_type == "bank_transfer":
        va_numbers = response.get("va_numbers") or []
        va_number = ""
        bank = ""
        if va_numbers:
            first = va_numbers[0] or {}
            va_number = str(first.get("va_number") or "")
            bank = str(first.get("bank") or "")
        va_number = va_number or str(response.get("permata_va_number") or "")
        return {
            "type": "present_to_customer",
            "descriptor": method_label,
            "value": va_number,
            "value_type": "text",
            "values": [{"label": f"{(bank or method_label).upper()} VA Number", "value": va_number}] if va_number else [],
            "raw": response,
        }

    if payment_type == "echannel":
        values = [
            {"label": "Company Code", "value": str(response.get("biller_code") or "")},
            {"label": "Payment Code", "value": str(response.get("bill_key") or "")},
        ]
        values = [item for item in values if item["value"]]
        return {
            "type": "present_to_customer",
            "descriptor": method_label,
            "value": " / ".join(item["value"] for item in values),
            "value_type": "text",
            "values": values,
            "raw": response,
        }

    if payment_type == "gopay":
        qr_url = _core_action_url(response, "generate-qr-code")
        deeplink_url = _core_action_url(response, "deeplink-redirect")
        descriptor = "ShopeePay QRIS" if method_id == "shopeepay" else ("QRIS" if method_id in {"qris", "ovo_qris", "dana_qris"} else method_label)
        return {
            "type": "present_to_customer",
            "descriptor": descriptor,
            "value": qr_url,
            "value_type": "image_url",
            "url": deeplink_url,
            "redirect_url": deeplink_url,
            "actions": response.get("actions") or [],
            "raw": response,
        }

    return {"type": "present_to_customer", "descriptor": method_label, "value": "", "raw": response}


async def create_midtrans_core_payment_for_booking(
    *,
    module: str,
    booking_id: str | ObjectId,
    booking_code: str,
    customer: dict[str, Any],
    gross_amount: int | float,
    item_details: list[dict[str, Any]] | None = None,
    booking_collection: str = "bookings",
    payment_mode: str = "full_payment",
    metadata: dict[str, Any] | None = None,
    selected_payment_method: str,
    method_label: str = "",
) -> dict[str, Any]:
    now = now_utc()
    amount = midtrans_service.normalize_amount(gross_amount)
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero")

    method_id = str(selected_payment_method or "").strip()
    if not midtrans_core_supported(method_id):
        raise ValueError("Selected payment method is not supported by Midtrans Core API")

    payment_code = await generate_payment_code(now)
    order_id = make_order_id(payment_code)
    expires_at = now + timedelta(hours=24)
    base_url = public_base_url()
    items = normalize_item_details(item_details or [], amount)
    method_label = method_label or method_id.replace("_", " ").title()

    checkout_action: dict[str, Any] = {
        "type": "present_to_customer",
        "descriptor": method_label,
        "value": None,
        "message": None,
    }
    charge_payload = _core_charge_payload(
        method_id=method_id,
        order_id=order_id,
        amount=amount,
        customer=customer,
        items=items,
        base_url=base_url,
    )

    payment_doc: dict[str, Any] = {
        "payment_code": payment_code,
        "gateway": "midtrans",
        "gateway_reference": order_id,
        "gateway_status": "pending",
        "gateway_mode": "production" if settings.MIDTRANS_IS_PRODUCTION else "sandbox",
        "provider": {"name": "midtrans", "reference": order_id},
        "checkout_action": checkout_action,
        "provider_payload": {"order_id": order_id, "core_payload": charge_payload},
        "source": {
            "type": "booking",
            "module": module,
            "collection": booking_collection,
            "id": ObjectId(booking_id) if ObjectId.is_valid(str(booking_id)) else str(booking_id),
            "booking_code": booking_code,
        },
        "customer": customer,
        "currency": "IDR",
        "gross_amount": amount,
        "payable_amount": amount,
        "payment_mode": payment_mode,
        "item_details": items,
        "selected_payment_method": method_id,
        "enabled_payments": [],
        "midtrans": {
            "order_id": order_id,
            "snap_token": None,
            "redirect_url": None,
            "transaction_id": None,
            "payment_type": charge_payload["payment_type"],
            "transaction_status": "pending",
            "fraud_status": None,
            "enabled_payments": [],
            "selected_payment_method": method_id,
            "raw_notifications": [],
        },
        "status": "pending",
        "metadata": metadata or {},
        "expires_at": expires_at,
        "paid_at": None,
        "created_at": now,
        "updated_at": now,
    }

    if midtrans_service.configured:
        charge = await midtrans_service.create_core_charge(charge_payload)
        checkout_action = _checkout_action_from_core(method_id, method_label, charge)
        payment_doc["checkout_action"] = checkout_action
        payment_doc["provider_payload"] = {"order_id": order_id, "core_payload": charge_payload, "core_response": charge}
        payment_doc["midtrans"]["charge_response"] = charge
        payment_doc["midtrans"]["transaction_id"] = charge.get("transaction_id")
        payment_doc["midtrans"]["payment_type"] = charge.get("payment_type") or charge_payload["payment_type"]
        payment_doc["midtrans"]["transaction_status"] = charge.get("transaction_status") or "pending"
        payment_doc["midtrans"]["fraud_status"] = charge.get("fraud_status")
    else:
        payment_doc["status"] = "gateway_not_configured"
        payment_doc["gateway_status"] = "gateway_not_configured"
        payment_doc["midtrans"]["error"] = "MIDTRANS_SERVER_KEY is not configured"
        payment_doc["checkout_action"]["message"] = "MIDTRANS_SERVER_KEY is not configured"

    result = await get_collection("payments").insert_one(payment_doc)
    payment_doc["_id"] = result.inserted_id

    await attach_payment_to_booking(booking_collection=booking_collection, booking_id=booking_id, payment=payment_doc)
    return payment_doc


async def create_payment_for_booking(
    *,
    module: str,
    booking_id: str | ObjectId,
    booking_code: str,
    customer: dict[str, Any],
    gross_amount: int | float,
    item_details: list[dict[str, Any]] | None = None,
    booking_collection: str = "bookings",
    payment_mode: str = "full_payment",
    metadata: dict[str, Any] | None = None,
    enabled_payments: list[str] | None = None,
    selected_payment_method: str | None = None,
) -> dict[str, Any]:
    now = now_utc()
    amount = midtrans_service.normalize_amount(gross_amount)
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero")

    normalized_enabled_payments = normalize_enabled_payments(enabled_payments)
    selected_payment_method = str(selected_payment_method or (normalized_enabled_payments[0] if len(normalized_enabled_payments) == 1 else "")).strip() or None

    payment_code = await generate_payment_code(now)
    order_id = make_order_id(payment_code)
    expires_at = now + timedelta(hours=24)
    base_url = public_base_url()
    items = normalize_item_details(item_details or [], amount)

    payment_doc: dict[str, Any] = {
        "payment_code": payment_code,
        "gateway": "midtrans",
        "gateway_reference": order_id,
        "gateway_status": "pending",
        "gateway_mode": "production" if settings.MIDTRANS_IS_PRODUCTION else "sandbox",
        "provider": {"name": "midtrans", "reference": order_id},
        "checkout_action": {"type": "midtrans_snap", "snap_token": None, "redirect_url": None, "enabled_payments": normalized_enabled_payments},
        "provider_payload": {},
        "source": {
            "type": "booking",
            "module": module,
            "collection": booking_collection,
            "id": ObjectId(booking_id) if ObjectId.is_valid(str(booking_id)) else str(booking_id),
            "booking_code": booking_code,
        },
        "customer": customer,
        "currency": "IDR",
        "gross_amount": amount,
        "payable_amount": amount,
        "payment_mode": payment_mode,
        "item_details": items,
        "selected_payment_method": selected_payment_method,
        "enabled_payments": normalized_enabled_payments,
        "midtrans": {
            "order_id": order_id,
            "snap_token": None,
            "redirect_url": None,
            "transaction_id": None,
            "payment_type": None,
            "transaction_status": "pending",
            "fraud_status": None,
            "enabled_payments": normalized_enabled_payments,
            "selected_payment_method": selected_payment_method,
            "raw_notifications": [],
        },
        "status": "pending",
        "metadata": metadata or {},
        "expires_at": expires_at,
        "paid_at": None,
        "created_at": now,
        "updated_at": now,
    }

    snap_payload = {
        "transaction_details": {"order_id": order_id, "gross_amount": amount},
        "customer_details": midtrans_customer(customer),
        "item_details": items,
        "callbacks": {
            "finish": f"{base_url}/payments/finish?order_id={order_id}",
            "unfinish": f"{base_url}/payments/unfinish?order_id={order_id}",
            "error": f"{base_url}/payments/error?order_id={order_id}",
        },
        "expiry": {"unit": "hour", "duration": 24},
    }
    if normalized_enabled_payments:
        snap_payload["enabled_payments"] = normalized_enabled_payments

    if midtrans_service.configured:
        snap = await midtrans_service.create_snap_transaction(snap_payload)
        snap_token = snap.get("token")
        redirect_url = snap.get("redirect_url")
        payment_doc["midtrans"]["snap_token"] = snap_token
        payment_doc["midtrans"]["redirect_url"] = redirect_url
        payment_doc["midtrans"]["snap_response"] = snap
        payment_doc["checkout_action"] = {"type": "midtrans_snap", "snap_token": snap_token, "redirect_url": redirect_url, "enabled_payments": normalized_enabled_payments}
        payment_doc["provider_payload"] = {"order_id": order_id, "snap_token": snap_token, "redirect_url": redirect_url, "enabled_payments": normalized_enabled_payments}
    else:
        payment_doc["status"] = "gateway_not_configured"
        payment_doc["gateway_status"] = "gateway_not_configured"
        payment_doc["midtrans"]["error"] = "MIDTRANS_SERVER_KEY is not configured"
        payment_doc["checkout_action"]["message"] = "MIDTRANS_SERVER_KEY is not configured"

    result = await get_collection("payments").insert_one(payment_doc)
    payment_doc["_id"] = result.inserted_id

    await attach_payment_to_booking(booking_collection=booking_collection, booking_id=booking_id, payment=payment_doc)
    return payment_doc


async def attach_payment_to_booking(*, booking_collection: str, booking_id: str | ObjectId, payment: dict[str, Any]) -> None:
    if not ObjectId.is_valid(str(booking_id)):
        return
    await get_collection(booking_collection).update_one(
        {"_id": ObjectId(str(booking_id))},
        {
            "$set": {
                "payment": {
                    "status": payment.get("status"),
                    "payment_id": payment.get("_id"),
                    "payment_code": payment.get("payment_code"),
                    "method": payment.get("gateway") or "midtrans",
                    "gateway": payment.get("gateway") or "midtrans",
                    "gateway_reference": payment.get("gateway_reference"),
                    "checkout_action": payment.get("checkout_action") or {},
                    "selected_payment_method": payment.get("selected_payment_method"),
                    "enabled_payments": payment.get("enabled_payments") or [],
                    "gross_amount": payment.get("gross_amount"),
                    "paid_amount": payment.get("gross_amount") if payment.get("status") == "paid" else 0,
                    "paid_at": payment.get("paid_at"),
                    "redirect_url": (payment.get("checkout_action") or {}).get("redirect_url") or (payment.get("midtrans") or {}).get("redirect_url"),
                    "snap_token": (payment.get("checkout_action") or {}).get("snap_token") or (payment.get("midtrans") or {}).get("snap_token"),
                },
                "selected_payment_method": payment.get("selected_payment_method"),
                "payment_status": payment.get("status"),
                "updated_at": now_utc(),
            }
        },
    )


async def get_payment_by_order_id(order_id: str) -> dict[str, Any] | None:
    return await get_collection("payments").find_one({"midtrans.order_id": order_id})


async def get_payment_by_code(payment_code: str) -> dict[str, Any] | None:
    return await get_collection("payments").find_one({"payment_code": payment_code})


async def update_payment_from_midtrans_payload(payload: dict[str, Any], *, verified: bool = True) -> dict[str, Any] | None:
    order_id = str(payload.get("order_id") or "")
    if not order_id:
        return None

    payment = await get_payment_by_order_id(order_id)
    if not payment:
        return None

    status = midtrans_service.map_payment_status(payload)
    now = now_utc()
    paid_at = payment.get("paid_at")
    if status == "paid" and not paid_at:
        paid_at = now

    await get_collection("payments").update_one(
        {"_id": payment["_id"]},
        {
            "$set": {
                "status": status,
                "gateway_status": status,
                "paid_at": paid_at,
                "updated_at": now,
                "midtrans.transaction_id": payload.get("transaction_id"),
                "midtrans.payment_type": payload.get("payment_type"),
                "midtrans.transaction_status": payload.get("transaction_status"),
                "midtrans.fraud_status": payload.get("fraud_status"),
                "midtrans.last_notification": payload,
                "midtrans.last_notification_verified": verified,
            },
            "$push": {"midtrans.raw_notifications": {"received_at": now, "verified": verified, "payload": payload}},
        },
    )

    payment["status"] = status
    payment["gateway_status"] = status
    payment["paid_at"] = paid_at
    await update_booking_after_payment(payment, status, paid_at)
    return await get_collection("payments").find_one({"_id": payment["_id"]})


async def _sync_rental_locks_after_payment(*, booking_collection: str, booking_id: str | ObjectId, status: str) -> None:
    if booking_collection != "bookings" or not ObjectId.is_valid(str(booking_id)):
        return
    booking = await get_collection(booking_collection).find_one(
        {"_id": ObjectId(str(booking_id))},
        {"source": 1, "availability": 1, "rental_details": 1, "product_slug": 1},
    )
    if not booking:
        return
    availability = booking.get("availability") or {}
    is_rental = booking.get("source") == "public_rental" or bool(availability.get("unit_slug")) or bool(booking.get("rental_details"))
    if not is_rental:
        return

    if status == "paid":
        await confirm_booking_locks(booking_id)
    elif status in FINAL_FAILED_STATUSES:
        await release_booking_locks(booking_id, reason=f"payment_{status}")


async def update_booking_after_payment(payment: dict[str, Any], status: str, paid_at: datetime | None) -> None:
    source = payment.get("source") or {}
    booking_collection = source.get("collection") or "bookings"
    booking_id = source.get("id")
    if not ObjectId.is_valid(str(booking_id)):
        return

    booking_status = None
    if status == "paid":
        booking_status = "confirmed"
    elif status in FINAL_FAILED_STATUSES:
        booking_status = f"payment_{status}"
    elif status == "payment_review":
        booking_status = "payment_review"
    elif status == "pending":
        booking_status = "pending_payment"

    set_values: dict[str, Any] = {
        "payment.status": status,
        "payment.paid_at": paid_at,
        "payment.paid_amount": payment.get("gross_amount") if status == "paid" else 0,
        "payment.gateway_status": payment.get("gateway_status") or status,
        "payment_status": status,
        "updated_at": now_utc(),
    }
    if booking_status:
        set_values["status"] = booking_status

    await get_collection(booking_collection).update_one({"_id": ObjectId(str(booking_id))}, {"$set": set_values})
    await _sync_rental_locks_after_payment(booking_collection=booking_collection, booking_id=booking_id, status=status)

    if status == "paid":
        await ensure_ride_otp_for_booking(booking_collection=booking_collection, booking_id=booking_id)
        await dispatch_paid_booking(booking_collection, booking_id)


async def create_payment_indexes() -> None:
    payments = get_collection("payments")
    await payments.create_index("payment_code", unique=True)
    await payments.create_index("midtrans.order_id", unique=True)
    await payments.create_index("gateway")
    await payments.create_index("gateway_reference")
    await payments.create_index("status")
    await payments.create_index("source.module")
    await payments.create_index("source.id")
    await payments.create_index("selected_payment_method")
    await payments.create_index("created_at")
