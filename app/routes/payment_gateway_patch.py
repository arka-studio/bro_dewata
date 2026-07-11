from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from bson import ObjectId

from app.core.database import get_collection
from app.routes import checkout_routes, payment_routes
from app.services.doku import doku_snap_client
from app.services.doku.va_payload import normalize_create_va_payload
from app.services.doku.webhook_service import apply_doku_status_payload
from app.services.payment_flow_service import ADAPTERS
from app.services.payment_service import now_utc

logger = logging.getLogger(__name__)
_previous_sync_pending_payment = payment_routes._sync_pending_payment
_previous_create_virtual_account = doku_snap_client.create_virtual_account
DOKU_STATUS_SYNC_INTERVAL_SECONDS = 60


def _as_utc(value):
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def _create_virtual_account_without_closed_limits(payload):
    return await _previous_create_virtual_account(normalize_create_va_payload(payload))


async def _find_gateway_reusable_payment(booking_oid: ObjectId, payment_method: str):
    return await get_collection("payments").find_one(
        {
            "source.collection": "bookings",
            "source.id": booking_oid,
            "selected_payment_method": payment_method,
            "status": {"$in": ["pending", "payment_review"]},
            "expires_at": {"$gt": now_utc()},
            "$or": [
                {"checkout_action.type": {"$in": ["midtrans_snap", "present_to_customer", "redirect"]}},
                {"midtrans.snap_token": {"$exists": True, "$nin": [None, ""]}},
                {"xendit.payment_request_id": {"$exists": True, "$nin": [None, ""]}},
            ],
        },
        sort=[("created_at", -1)],
    )


async def _sync_gateway_pending_payment(payment):
    if not payment or payment.get("status") not in {"pending", "payment_review"}:
        return payment
    gateway = str(payment.get("gateway") or "midtrans").strip().lower()
    if gateway != "doku":
        return await _previous_sync_pending_payment(payment)

    now = _as_utc(now_utc()) or datetime.now(timezone.utc)
    created_at = _as_utc(payment.get("created_at"))
    if created_at and created_at > now - timedelta(seconds=DOKU_STATUS_SYNC_INTERVAL_SECONDS):
        return payment
    last_sync = _as_utc(payment.get("last_provider_sync_at"))
    if last_sync and last_sync > now - timedelta(seconds=DOKU_STATUS_SYNC_INTERVAL_SECONDS):
        return payment
    adapter = ADAPTERS.get("doku")
    if not adapter:
        return payment

    await get_collection("payments").update_one(
        {"_id": payment["_id"]},
        {"$set": {"last_provider_sync_at": now}},
    )
    try:
        payload = await adapter.sync_payment(payment)
    except Exception as exc:
        logger.warning("Unable to sync DOKU payment %s: %s", payment.get("payment_code"), exc)
        await get_collection("payments").update_one(
            {"_id": payment["_id"]},
            {"$set": {"last_provider_sync_error": str(exc), "updated_at": now_utc()}},
        )
        return payment
    if not payload:
        return payment

    result = await apply_doku_status_payload(payment, payload)
    return result.get("payment") or await get_collection("payments").find_one({"_id": payment["_id"]})


doku_snap_client.create_virtual_account = _create_virtual_account_without_closed_limits
checkout_routes._find_reusable_payment = _find_gateway_reusable_payment
payment_routes._find_reusable_payment = _find_gateway_reusable_payment
payment_routes._sync_pending_payment = _sync_gateway_pending_payment
