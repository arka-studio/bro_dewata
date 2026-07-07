from __future__ import annotations

import logging
from typing import Any

from app.services.xendit_webhook_helpers import SUPPORTED_XENDIT_EVENTS, webhook_event_name

logger = logging.getLogger(__name__)


async def process_xendit_webhook(payload: dict[str, Any], *, raw_body: bytes) -> dict[str, Any]:
    event = webhook_event_name(payload)
    if event not in SUPPORTED_XENDIT_EVENTS:
        logger.info("Ignoring unsupported Xendit webhook event: %s", event or "<missing>")
        return {"processed": False, "ignored": True, "event": event}
    return {"processed": False, "event": event}
