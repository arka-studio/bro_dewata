from __future__ import annotations

import logging

from bson import ObjectId

from app.core.database import get_collection
from app.routes import checkout_routes, payment_routes
from app.services.payment_gateways.xendit_adapter import XenditPaymentAdapter
from app.services.payment_flow_service import ADAPTERS
from app.services.payment_index_migration import ensure_multi_gateway_payment_indexes
from app.services.payment_service import now_utc, update_booking_after_payment
from app.services.xendit_service import xendit_service
from app.services.xendit_time import payment_request_expiry

logger = logging.getLogger(__name__)
_original_sync_pending_payment = payment_routes._sync_pending_payment


class IndexedXenditPaymentAdapter(XenditPaymentAdapter):
    async def create_payment(self, context):
        await ensure_multi_gateway_payment_indexes()
        return await super().create_payment(context)


ADAPTERS["xendit"] = IndexedXenditPaymentAdapter()


async def _find_gateway_reusable_payment(
    booking_oid: ObjectId,
    payment_method: str,
):
    return await get_collection("payments").find_one(
        {
            "source.collection": "bookings",
            "source.id": booking_oid,
            "selected_payment_method": payment_method,
            "status": {"$in": ["pending", "payment_review"]},
            "expires_at": {"$gt": now_utc()},
            "$or": [
                {"midtrans.snap_token": {"$exists": True, "$nin": [None, ""]}},
                {"xendit.payment_request_id": {"$exists": True, "$nin": [None, ""]}},
            ],
        },
        sort=[("created_at", -1)],
    )


async def _sync_gateway_pending_payment(payment):
    if not payment or payment.get("status") not in {"pending", "payment_review"}:
        return payment
    if str(payment.get("gateway") or "midtrans").lower() != "xendit":
        return await _original_sync_pending_payment(payment)

    request_id = str((payment.get("xendit") or {}).get("payment_request_id") or "").strip()
    if not request_id:
        return payment

    try:
        payload = await xendit_service.get_payment_request(request_id)
    except Exception as exc:
        logger.warning("Unable to sync Xendit payment %s: %s", request_id, exc)
        return payment

    status = xendit_service.map_payment_status(payload)
    now = now_utc()
    paid_at = payment.get("paid_at") or (now if status == "paid" else None)
    action = xendit_service.normalize_checkout_action(payload)
    expiry = payment_request_expiry(payload)
    set_values = {
        "status": status,
        "gateway_status": status,
        "paid_at": paid_at,
        "checkout_action": action,
        "provider_payload.status": payload.get("status"),
        "provider_payload.actions": payload.get("actions") or [],
        "xendit.status": payload.get("status"),
        "xendit.actions": payload.get("actions") or [],
        "xendit.raw_response": payload,
        "updated_at": now,
    }
    if expiry:
        set_values["expires_at"] = expiry

    await get_collection("payments").update_one(
        {"_id": payment["_id"]},
        {"$set": set_values},
    )
    payment.update({"status": status, "gateway_status": status, "paid_at": paid_at, "checkout_action": action})
    if expiry:
        payment["expires_at"] = expiry
    await update_booking_after_payment(payment, status, paid_at)
    return await get_collection("payments").find_one({"_id": payment["_id"]})


checkout_routes._find_reusable_payment = _find_gateway_reusable_payment
payment_routes._sync_pending_payment = _sync_gateway_pending_payment
