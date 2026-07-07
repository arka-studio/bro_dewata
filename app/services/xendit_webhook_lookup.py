from __future__ import annotations

from typing import Any

from app.core.database import get_collection
from app.services.xendit_webhook_identity import payment_identifiers


async def find_payment_for_webhook(payload: dict[str, Any]) -> dict[str, Any] | None:
    identifiers = payment_identifiers(payload)
    queries: list[dict[str, Any]] = []

    request_id = identifiers["payment_request_id"]
    reference_id = identifiers["reference_id"]
    payment_code = identifiers["payment_code"]

    if request_id:
        queries.extend([
            {"xendit.payment_request_id": request_id},
            {"gateway_reference": request_id},
        ])
    if reference_id:
        queries.extend([
            {"xendit.reference_id": reference_id},
            {"payment_code": reference_id},
        ])
    if payment_code and payment_code != reference_id:
        queries.append({"payment_code": payment_code})

    if not queries:
        return None

    return await get_collection("payments").find_one({
        "gateway": "xendit",
        "$or": queries,
    })
