from __future__ import annotations

import hashlib
import logging
from decimal import Decimal
from typing import Any

from pymongo import ReturnDocument

from app.core.database import get_collection
from app.services.doku.status import (
    map_doku_status,
    paid_at_from_payload,
    payment_identifiers,
    provider_status,
    webhook_amount,
)
from app.services.payment_service import now_utc, update_booking_after_payment

logger = logging.getLogger(__name__)


def webhook_fingerprint(raw_body: bytes, request_id: str = "") -> str:
    return hashlib.sha256(request_id.encode("utf-8") + b":" + raw_body).hexdigest()


def _lookup_query(payload: dict[str, Any]) -> dict[str, Any] | None:
    identifiers = payment_identifiers(payload)
    clauses: list[dict[str, Any]] = []
    invoice = identifiers.get("invoice_number")
    if invoice:
        clauses.extend(
            [
                {"doku.invoice_number": invoice},
                {"doku.partner_reference_no": invoice},
                {"gateway_reference": invoice},
                {"payment_code": invoice},
            ]
        )
    trx_id = identifiers.get("trx_id")
    if trx_id:
        clauses.extend([{"doku.invoice_number": trx_id}, {"doku.reference_no": trx_id}, {"gateway_reference": trx_id}])
    reference = identifiers.get("reference_no")
    if reference:
        clauses.extend([{"doku.reference_no": reference}, {"gateway_reference": reference}])
    partner_reference = identifiers.get("partner_reference_no")
    if partner_reference:
        clauses.extend([{"doku.partner_reference_no": partner_reference}, {"doku.invoice_number": partner_reference}])
    va_no = identifiers.get("virtual_account_no")
    if va_no:
        clauses.append({"doku.virtual_account_no": va_no})
    return {"gateway": "doku", "$or": clauses} if clauses else None


async def find_doku_payment(payload: dict[str, Any]) -> dict[str, Any] | None:
    query = _lookup_query(payload)
    if not query:
        return None
    return await get_collection("payments").find_one(query, sort=[("created_at", -1)])


def _amount_matches(payment: dict[str, Any], payload: dict[str, Any]) -> bool:
    incoming = webhook_amount(payload)
    if incoming is None:
        return True
    expected = Decimal(str(payment.get("gross_amount") or 0)).quantize(Decimal("0.01"))
    return incoming == expected


def _status_values(payment: dict[str, Any], payload: dict[str, Any]) -> tuple[dict[str, Any], str, Any]:
    doku = payment.get("doku") or {}
    current_status = str(payment.get("status") or "pending")
    mode = str(doku.get("integration_mode") or "")
    status = map_doku_status(payload, current_status=current_status, integration_mode=mode)
    paid_at = payment.get("paid_at")
    if status == "paid" and not paid_at:
        paid_at = paid_at_from_payload(payload) or now_utc()
    values: dict[str, Any] = {
        "status": status,
        "gateway_status": status,
        "paid_at": paid_at,
        "doku.status": provider_status(payload) or status.upper(),
        "doku.last_payload": payload,
        "updated_at": now_utc(),
    }
    identifiers = payment_identifiers(payload)
    if identifiers.get("reference_no"):
        values["doku.reference_no"] = identifiers["reference_no"]
        values["gateway_reference"] = identifiers["reference_no"]
        values["provider.reference"] = identifiers["reference_no"]
    if identifiers.get("partner_reference_no"):
        values["doku.partner_reference_no"] = identifiers["partner_reference_no"]
    if identifiers.get("virtual_account_no"):
        values["doku.virtual_account_no"] = identifiers["virtual_account_no"]
    va_data = payload.get("virtualAccountData") if isinstance(payload.get("virtualAccountData"), dict) else payload
    if va_data.get("paymentRequestId"):
        values["doku.payment_request_id"] = va_data.get("paymentRequestId")
    return values, status, paid_at


async def apply_doku_status_payload(
    payment: dict[str, Any],
    payload: dict[str, Any],
    *,
    notification: dict[str, Any] | None = None,
    fingerprint: str | None = None,
) -> dict[str, Any]:
    values, status, paid_at = _status_values(payment, payload)
    query: dict[str, Any] = {"_id": payment["_id"]}
    update: dict[str, Any] = {"$set": values}
    if fingerprint:
        query["doku.webhook_fingerprints"] = {"$ne": fingerprint}
        update["$addToSet"] = {"doku.webhook_fingerprints": fingerprint}
    if notification:
        update["$push"] = {"doku.raw_notifications": {"$each": [notification], "$slice": -100}}

    previous = await get_collection("payments").find_one_and_update(
        query,
        update,
        return_document=ReturnDocument.BEFORE,
    )
    if not previous:
        return {"processed": False, "duplicate": bool(fingerprint), "status": payment.get("status")}

    refreshed = await get_collection("payments").find_one({"_id": payment["_id"]})
    previous_status = str(previous.get("status") or "")
    if refreshed and previous_status != status:
        await update_booking_after_payment(refreshed, status, paid_at)
    return {"processed": True, "duplicate": False, "status": status, "payment": refreshed}


async def store_unmatched_doku_webhook(
    payload: dict[str, Any],
    *,
    raw_body: bytes,
    request_id: str,
    headers: dict[str, str],
) -> str:
    fingerprint = webhook_fingerprint(raw_body, request_id)
    await get_collection("doku_webhook_inbox").update_one(
        {"fingerprint": fingerprint},
        {
            "$setOnInsert": {
                "fingerprint": fingerprint,
                "payload": payload,
                "raw_body": raw_body.decode("utf-8", errors="replace"),
                "identifiers": payment_identifiers(payload),
                "headers": headers,
                "received_at": now_utc(),
                "resolved": False,
            },
            "$set": {"last_seen_at": now_utc()},
            "$inc": {"delivery_count": 1},
        },
        upsert=True,
    )
    return fingerprint


async def process_doku_webhook(
    payload: dict[str, Any],
    *,
    raw_body: bytes,
    request_id: str,
    headers: dict[str, str],
) -> dict[str, Any]:
    payment = await find_doku_payment(payload)
    if not payment:
        fingerprint = await store_unmatched_doku_webhook(
            payload,
            raw_body=raw_body,
            request_id=request_id,
            headers=headers,
        )
        logger.warning("Accepted unmatched DOKU webhook fingerprint=%s identifiers=%s", fingerprint, payment_identifiers(payload))
        return {
            "processed": False,
            "matched": False,
            "accepted": True,
            "fingerprint": fingerprint,
            "identifiers": payment_identifiers(payload),
        }

    if not _amount_matches(payment, payload):
        incoming = webhook_amount(payload)
        logger.error(
            "DOKU webhook amount mismatch payment=%s expected=%s incoming=%s",
            payment.get("payment_code"),
            payment.get("gross_amount"),
            incoming,
        )
        raise ValueError("DOKU payment amount does not match")

    fingerprint = webhook_fingerprint(raw_body, request_id)
    notification = {
        "received_at": now_utc(),
        "request_id": request_id,
        "fingerprint": fingerprint,
        "provider_status": provider_status(payload),
        "payload": payload,
    }
    result = await apply_doku_status_payload(
        payment,
        payload,
        notification=notification,
        fingerprint=fingerprint,
    )
    return {
        **result,
        "matched": True,
        "payment_code": payment.get("payment_code"),
        "fingerprint": fingerprint,
    }


def safe_webhook_headers(headers: Any) -> dict[str, str]:
    allowed = {
        "client-id",
        "request-id",
        "request-timestamp",
        "x-partner-id",
        "x-external-id",
        "x-timestamp",
        "channel-id",
    }
    return {str(key).lower(): str(value) for key, value in headers.items() if str(key).lower() in allowed}


def va_success_response(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("virtualAccountData") if isinstance(payload.get("virtualAccountData"), dict) else payload
    keys = [
        "partnerServiceId",
        "customerNo",
        "virtualAccountNo",
        "virtualAccountName",
        "virtualAccountEmail",
        "virtualAccountPhone",
        "trxId",
        "paymentRequestId",
        "paidAmount",
        "virtualAccountTrxType",
        "additionalInfo",
    ]
    return {
        "responseCode": "2002500",
        "responseMessage": "Success",
        "virtualAccountData": {key: data.get(key) for key in keys if data.get(key) is not None},
    }
