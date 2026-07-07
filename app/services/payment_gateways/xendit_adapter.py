from __future__ import annotations

from typing import Any

from app.core.database import get_collection
from app.services.payment_gateways.base import PaymentGatewayAdapter, PaymentGatewayContext, PaymentGatewayResult
from app.services.payment_gateways.xendit_document import build_xendit_payment_document
from app.services.payment_gateways.xendit_payload import build_xendit_request_payload
from app.services.payment_gateways.xendit_support import channel_code_from_context, normalize_amount
from app.services.payment_service import attach_payment_to_booking, generate_payment_code, now_utc
from app.services.xendit_service import XenditAPIError, xendit_service
from app.services.xendit_time import payment_request_expiry


class XenditPaymentAdapter(PaymentGatewayAdapter):
    gateway_name = "xendit"

    async def create_payment(self, context: PaymentGatewayContext) -> PaymentGatewayResult:
        if not xendit_service.configured:
            raise RuntimeError("XENDIT_SECRET_KEY is not configured")

        amount = normalize_amount(context.gross_amount)
        channel_code = channel_code_from_context(context)
        payment_code = await generate_payment_code()
        payment = build_xendit_payment_document(
            context,
            payment_code=payment_code,
            amount=amount,
            channel_code=channel_code,
        )
        result = await get_collection("payments").insert_one(payment)
        payment["_id"] = result.inserted_id

        request_payload = build_xendit_request_payload(
            context,
            payment_code=payment_code,
            amount=amount,
            channel_code=channel_code,
        )
        try:
            response = await xendit_service.create_payment_request(request_payload)
        except XenditAPIError as exc:
            await self._mark_error(payment, exc)
            raise RuntimeError(str(exc)) from exc

        reference = str(response.get("payment_request_id") or payment_code)
        provider_status = str(response.get("status") or "PENDING").upper()
        status = xendit_service.map_payment_status(response)
        action = xendit_service.normalize_checkout_action(response)
        provider_expiry = payment_request_expiry(response)
        provider_payload = {
            "payment_request_id": response.get("payment_request_id"),
            "reference_id": response.get("reference_id") or payment_code,
            "channel_code": response.get("channel_code") or channel_code,
            "status": provider_status,
            "actions": response.get("actions") or [],
            "expires_at": provider_expiry,
        }

        values = {
            "gateway_reference": reference,
            "gateway_status": status,
            "provider": {"name": self.gateway_name, "reference": reference},
            "checkout_action": action,
            "provider_payload": provider_payload,
            "status": status,
            "xendit.payment_request_id": response.get("payment_request_id"),
            "xendit.reference_id": response.get("reference_id") or payment_code,
            "xendit.channel_code": response.get("channel_code") or channel_code,
            "xendit.status": provider_status,
            "xendit.actions": response.get("actions") or [],
            "xendit.raw_response": response,
            "updated_at": now_utc(),
        }
        if provider_expiry:
            values["expires_at"] = provider_expiry

        await get_collection("payments").update_one({"_id": payment["_id"]}, {"$set": values})
        payment.update({
            "gateway_reference": reference,
            "gateway_status": status,
            "provider": values["provider"],
            "checkout_action": action,
            "provider_payload": provider_payload,
            "status": status,
            "updated_at": values["updated_at"],
        })
        if provider_expiry:
            payment["expires_at"] = provider_expiry
        payment["xendit"].update({
            "payment_request_id": response.get("payment_request_id"),
            "reference_id": response.get("reference_id") or payment_code,
            "channel_code": response.get("channel_code") or channel_code,
            "status": provider_status,
            "actions": response.get("actions") or [],
            "raw_response": response,
        })

        await attach_payment_to_booking(
            booking_collection=context.booking_collection,
            booking_id=context.booking_id,
            payment=payment,
        )
        return PaymentGatewayResult(
            gateway=self.gateway_name,
            payment=payment,
            gateway_reference=reference,
            gateway_status=status,
            checkout_action=action,
            provider_payload=provider_payload,
        )

    async def _mark_error(self, payment: dict[str, Any], exc: XenditAPIError) -> None:
        await get_collection("payments").update_one(
            {"_id": payment["_id"]},
            {"$set": {
                "status": "gateway_error",
                "gateway_status": "gateway_error",
                "xendit.status": "GATEWAY_ERROR",
                "xendit.error": {
                    "message": str(exc),
                    "status_code": exc.status_code,
                    "payload": exc.payload,
                },
                "updated_at": now_utc(),
            }},
        )

    async def sync_payment(self, payment: dict[str, Any]) -> dict[str, Any] | None:
        payment_request_id = str((payment.get("xendit") or {}).get("payment_request_id") or "").strip()
        if not payment_request_id:
            return None
        return await xendit_service.get_payment_request(payment_request_id)

    def map_status(self, payload: dict[str, Any]) -> str:
        return xendit_service.map_payment_status(payload)
