from __future__ import annotations

import asyncio

from app.core.database import get_collection

_lock = asyncio.Lock()
_ready = False


async def ensure_multi_gateway_payment_indexes() -> None:
    """Make provider-specific unique indexes ignore documents for other gateways."""
    global _ready
    if _ready:
        return

    async with _lock:
        if _ready:
            return

        payments = get_collection("payments")
        indexes = await payments.index_information()
        target_name = "midtrans.order_id_1"
        current = indexes.get(target_name)

        compatible = bool(
            current
            and current.get("unique")
            and (current.get("sparse") or current.get("partialFilterExpression"))
        )
        if current and not compatible:
            await payments.drop_index(target_name)

        if not compatible:
            await payments.create_index(
                [("midtrans.order_id", 1)],
                name=target_name,
                unique=True,
                partialFilterExpression={"midtrans.order_id": {"$type": "string"}},
            )

        await payments.create_index("gateway")
        await payments.create_index("gateway_reference")
        await payments.create_index("xendit.payment_request_id")
        await payments.create_index("doku.invoice_number")
        await payments.create_index("doku.reference_no")
        await payments.create_index("doku.partner_reference_no")
        await payments.create_index("doku.virtual_account_no")
        await payments.create_index("doku.webhook_fingerprints")
        await payments.create_index("checkout_action.type")

        webhook_inbox = get_collection("doku_webhook_inbox")
        await webhook_inbox.create_index("fingerprint", unique=True)
        await webhook_inbox.create_index([("resolved", 1), ("received_at", -1)])

        snap_tokens = get_collection("doku_snap_access_tokens")
        await snap_tokens.create_index("token_hash", unique=True)
        await snap_tokens.create_index("expires_at", expireAfterSeconds=0)
        await snap_tokens.create_index([("doku_client_key", 1), ("expires_at", -1)])
        _ready = True
