from __future__ import annotations

import logging
from typing import Any

from pymongo import ReturnDocument

from app.core.database import get_collection
from app.services.payment_service import update_booking_after_payment
from app.services.xendit_webhook_helpers import SUPPORTED_XENDIT_EVENTS, webhook_event_name
from app.services.xendit_webhook_identity import payment_identifiers, webhook_fingerprint
from app.services.xendit_webhook_lookup import find_payment_for_webhook
from app.services.xendit_webhook_update import base_notification, build_status_values

logger = logging.getLogger(__name__)


async def process_xendit_webhook(
    payload: dict[str, Any],
    *,
    raw_body: bytes,
) -> dict[str, Any]:
    event = webhook_event_name(payload)
    if event not in SUPPORTED_XENDIT_EVENTS:
        logger.info("Ignoring unsupported Xendit webhook event: %s", event or "<missing>")
        return {"processed": False, "ignored": True, "event": event}

    payment = await find_payment_for_webhook(payload)
    if not payment:
        identifiers = payment_identifiers(payload)
        logger.warning(
            "Xendit webhook payment not found: event=%s identifiers=%s",
            event,
            identifiers,
        )
        return {
            "processed": False,
            "not_found": True,
            "event": event,
            "identifiers": identifiers,
        }

    fingerprint = webhook_fingerprint(raw_body, payload)
    values, status, paid_at = build_status_values(payment, payload, event)
    notification = base_notification(payload, event, fingerprint)

    previous = await get_collection("payments").find_one_and_update(
        {
            "_id": payment["_id"],
            "xendit.webhook_fingerprints": {"$ne": fingerprint},
        },
        {
            "$set": values,
            "$addToSet": {"xendit.webhook_fingerprints": fingerprint},
            "$push": {
                "xendit.raw_notifications": {
                    "$each": [notification],
                    "$slice": -100,
                }
            },
        },
        return_document=ReturnDocument.BEFORE,
    )

    if not previous:
        return {
            "processed": False,
            "duplicate": True,
            "event": event,
            "payment_code": payment.get("payment_code"),
        }

    refreshed = await get_collection("payments").find_one({"_id": payment["_id"]})
    previous_status = str(previous.get("status") or "")
    if refreshed and previous_status != status:
        await update_booking_after_payment(refreshed, status, paid_at)

    return {
        "processed": True,
        "duplicate": False,
        "event": event,
        "payment_code": payment.get("payment_code"),
        "status": status,
    }
