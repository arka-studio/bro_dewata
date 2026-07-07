from __future__ import annotations

from typing import Any

from app.core.database import get_collection
from app.services.payment_service import now_utc
from app.services.xendit_webhook_identity import payment_identifiers, webhook_fingerprint


async def store_unmatched_xendit_webhook(
    payload: dict[str, Any],
    *,
    raw_body: bytes,
    event: str,
) -> str:
    fingerprint = webhook_fingerprint(raw_body, payload)
    now = now_utc()
    inbox = get_collection("xendit_webhook_inbox")
    await inbox.create_index("fingerprint", unique=True)
    await inbox.create_index("status")
    await inbox.create_index("received_at")

    await inbox.update_one(
        {"fingerprint": fingerprint},
        {
            "$setOnInsert": {
                "fingerprint": fingerprint,
                "event": event,
                "identifiers": payment_identifiers(payload),
                "payload": payload,
                "status": "unmatched",
                "received_at": now,
                "created_at": now,
            },
            "$set": {"last_received_at": now},
            "$inc": {"delivery_count": 1},
        },
        upsert=True,
    )
    return fingerprint
