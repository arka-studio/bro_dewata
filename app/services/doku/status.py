from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

_TEXT_STATUS_MAP = {
    "PENDING": "pending",
    "PROCESSING": "pending",
    "REDIRECT": "pending",
    "AUTHORIZED": "payment_review",
    "SUCCESS": "paid",
    "PAID": "paid",
    "SETTLED": "paid",
    "COMPLETED": "paid",
    "FAILED": "failed",
    "DENIED": "failed",
    "EXPIRED": "expired",
    "ORDER_EXPIRED": "expired",
    "CANCELLED": "cancelled",
    "CANCELED": "cancelled",
    "REFUNDED": "refunded",
    "TIMEOUT": "payment_review",
}

_CODE_STATUS_MAP = {
    "00": "paid",
    "01": "pending",
    "02": "pending",
    "03": "pending",
    "04": "refunded",
    "05": "cancelled",
    "06": "failed",
    "07": "expired",
}


def _dig(payload: dict[str, Any], *path: str) -> Any:
    value: Any = payload
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def parse_amount(value: Any) -> Decimal | None:
    if isinstance(value, dict):
        value = value.get("value") or value.get("amount")
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _confirmed_va_payment(payload: dict[str, Any]) -> bool:
    """DOKU documents paymentRequestId as mandatory when VA payment happened."""
    va_data = payload.get("virtualAccountData") if isinstance(payload.get("virtualAccountData"), dict) else payload
    payment_request_id = str(va_data.get("paymentRequestId") or payload.get("paymentRequestId") or "").strip()
    paid_amount = parse_amount(va_data.get("paidAmount") or payload.get("paidAmount"))
    return bool(payment_request_id and paid_amount is not None and paid_amount > 0)


def _payment_flag_reason(payload: dict[str, Any]) -> str:
    reason = _dig(payload, "virtualAccountData", "paymentFlagReason") or payload.get("paymentFlagReason")
    if isinstance(reason, dict):
        reason = reason.get("english") or reason.get("indonesia")
    return str(reason or "").strip().upper()


def provider_status(payload: dict[str, Any]) -> str:
    # DOKU Checkout can report transaction.status=PENDING while the Checkout
    # order itself is already ORDER_EXPIRED. Treat the explicit order lifecycle
    # status as authoritative for expiry so the payment cannot remain pending.
    order_status = str(_dig(payload, "order", "status") or "").strip().upper()
    if order_status == "ORDER_EXPIRED":
        return order_status

    candidates = [
        payload.get("transactionStatus"),
        payload.get("latestTransactionStatus"),
        payload.get("paymentFlagStatus"),
        payload.get("status"),
        _dig(payload, "transaction", "status"),
        _dig(payload, "order", "status"),
        _dig(payload, "virtualAccountData", "paymentFlagStatus"),
        _dig(payload, "virtualAccountData", "latestTransactionStatus"),
        _dig(payload, "qrData", "latestTransactionStatus"),
        _dig(payload, "response", "transaction", "status"),
    ]
    for candidate in candidates:
        value = str(candidate or "").strip().upper()
        if value:
            return value

    reason = _payment_flag_reason(payload)
    if reason:
        if any(word in reason for word in ("PENDING", "BELUM TERBAYAR", "UNPAID")):
            return "PENDING"
        if any(word in reason for word in ("SUCCESS", "PAID", "TERBAYAR")):
            return "SUCCESS"
        if "EXPIRED" in reason or "KADALUARSA" in reason:
            return "EXPIRED"
        if "FAILED" in reason or "GAGAL" in reason:
            return "FAILED"

    if _confirmed_va_payment(payload):
        return "SUCCESS"
    return ""


def map_doku_status(payload: dict[str, Any], *, current_status: str = "pending", integration_mode: str = "") -> str:
    raw = provider_status(payload)
    mapped = _CODE_STATUS_MAP.get(raw, _TEXT_STATUS_MAP.get(raw, current_status or "pending"))
    if integration_mode == "checkout" and raw == "FAILED" and current_status in {"pending", "payment_review"}:
        return current_status or "pending"
    if current_status == "paid" and mapped not in {"paid", "refunded"}:
        return "paid"
    if current_status == "refunded":
        return "refunded"
    return mapped


def webhook_amount(payload: dict[str, Any]) -> Decimal | None:
    candidates = [
        payload.get("paidAmount"),
        payload.get("amount"),
        payload.get("transAmount"),
        _dig(payload, "order", "amount"),
        _dig(payload, "virtualAccountData", "paidAmount"),
        _dig(payload, "virtualAccountData", "totalAmount"),
        _dig(payload, "response", "order", "amount"),
    ]
    for candidate in candidates:
        parsed = parse_amount(candidate)
        if parsed is not None:
            return parsed
    return None


def payment_identifiers(payload: dict[str, Any]) -> dict[str, str]:
    candidates = {
        "invoice_number": (
            _dig(payload, "order", "invoice_number")
            or _dig(payload, "order", "invoiceNumber")
            or payload.get("invoice_number")
            or payload.get("invoiceNumber")
        ),
        "trx_id": payload.get("trxId") or _dig(payload, "virtualAccountData", "trxId"),
        "reference_no": (
            payload.get("referenceNo")
            or payload.get("originalReferenceNo")
            or _dig(payload, "virtualAccountData", "referenceNo")
        ),
        "partner_reference_no": (
            payload.get("partnerReferenceNo")
            or payload.get("originalPartnerReferenceNo")
            or _dig(payload, "virtualAccountData", "partnerReferenceNo")
        ),
        "virtual_account_no": (
            payload.get("virtualAccountNo") or _dig(payload, "virtualAccountData", "virtualAccountNo")
        ),
    }
    return {key: str(value).strip() for key, value in candidates.items() if str(value or "").strip()}


def paid_at_from_payload(payload: dict[str, Any]) -> datetime | None:
    candidates = [
        payload.get("transactionDate"),
        payload.get("paidTime"),
        payload.get("paymentDate"),
        payload.get("trxDateTime"),
        _dig(payload, "virtualAccountData", "paidTime"),
        _dig(payload, "virtualAccountData", "trxDateTime"),
        _dig(payload, "transaction", "date"),
    ]
    for value in candidates:
        text = str(value or "").strip()
        if not text:
            continue
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            continue
    return None
