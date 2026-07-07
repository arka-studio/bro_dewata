from __future__ import annotations

import logging
import secrets

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.routes import admin_products
from app.services.xendit_webhook_helpers import webhook_event_name
from app.services.xendit_webhook_inbox import store_unmatched_xendit_webhook
from app.services.xendit_webhook_service import process_xendit_webhook

router = admin_products.router
logger = logging.getLogger(__name__)


def _verify_callback_token(received: str | None) -> None:
    expected = str(settings.XENDIT_WEBHOOK_TOKEN or "").strip()
    if not expected:
        logger.error("XENDIT_WEBHOOK_TOKEN is not configured")
        raise HTTPException(status_code=503, detail="Xendit webhook is not configured")

    supplied = str(received or "").strip()
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Invalid Xendit callback token")


@router.post("/api/payments/xendit/webhook", tags=["Payments"])
async def xendit_payment_webhook(request: Request):
    _verify_callback_token(request.headers.get("x-callback-token"))

    raw_body = await request.body()
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid Xendit webhook payload") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid Xendit webhook payload")

    result = await process_xendit_webhook(payload, raw_body=raw_body)
    if result.get("not_found"):
        fingerprint = await store_unmatched_xendit_webhook(
            payload,
            raw_body=raw_body,
            event=webhook_event_name(payload),
        )
        logger.warning(
            "Accepted unmatched Xendit webhook: event=%s fingerprint=%s identifiers=%s",
            webhook_event_name(payload),
            fingerprint,
            result.get("identifiers"),
        )
        result = {
            **result,
            "not_found": False,
            "accepted": True,
            "matched": False,
            "fingerprint": fingerprint,
        }
    return JSONResponse({"ok": True, **result})
