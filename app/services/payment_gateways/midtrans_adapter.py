from __future__ import annotations

from typing import Any

from app.core.database import get_collection
from app.services.midtrans_service import midtrans_service
from app.services.payment_gateways.base import PaymentGatewayAdapter, PaymentGatewayContext, PaymentGatewayResult
from app.services.payment_service import (
    create_midtrans_core_payment_for_booking,
    create_payment_for_booking,
    midtrans_core_supported,
    now_utc,
)


class MidtransPaymentAdapter(PaymentGatewayAdapter):
    gateway_name = "midtrans"

    async def create_payment(self, context: PaymentGatewayContext) -> PaymentGatewayResult:
        method_config = context.method_config or {}
        enabled_payments = method_config.get("enabled_payments") or (method_config.get("midtrans") or {}).get("enabled_payments") or []
        metadata = {
            **(context.metadata or {}),
            "payment_gateway": self.gateway_name,
            "payment_method_gateway": self.gateway_name,
        }

        if midtrans_core_supported(context.selected_payment_method):
            payment = await create_midtrans_core_payment_for_booking(
                module=context.module,
                booking_id=context.booking_id,
                booking_code=context.booking_code,
                customer=context.customer,
                gross_amount=context.gross_amount,
                item_details=context.item_details,
                booking_collection=context.booking_collection,
                payment_mode=context.payment_mode,
                metadata=metadata,
                selected_payment_method=str(context.selected_payment_method or ""),
                method_label=str(method_config.get("label") or context.selected_payment_method or ""),
            )
        else:
            payment = await create_payment_for_booking(
                module=context.module,
                booking_id=context.booking_id,
                booking_code=context.booking_code,
                customer=context.customer,
                gross_amount=context.gross_amount,
                item_details=context.item_details,
                booking_collection=context.booking_collection,
                payment_mode=context.payment_mode,
                metadata=metadata,
                enabled_payments=enabled_payments,
                selected_payment_method=context.selected_payment_method,
            )

        midtrans = payment.get("midtrans") or {}
        checkout_action = payment.get("checkout_action") or {
            "type": "midtrans_snap",
            "snap_token": midtrans.get("snap_token"),
            "redirect_url": midtrans.get("redirect_url"),
            "enabled_payments": enabled_payments,
        }
        gateway_reference = midtrans.get("order_id") or payment.get("payment_code")
        provider_payload = payment.get("provider_payload") or {
            "order_id": midtrans.get("order_id"),
            "snap_token": midtrans.get("snap_token"),
            "redirect_url": midtrans.get("redirect_url"),
            "enabled_payments": enabled_payments,
        }

        await self._apply_generic_fields(payment, gateway_reference, checkout_action, provider_payload)
        payment.update(
            {
                "gateway": self.gateway_name,
                "gateway_reference": gateway_reference,
                "gateway_status": payment.get("status") or "pending",
                "checkout_action": checkout_action,
                "provider": {"name": self.gateway_name, "reference": gateway_reference},
            }
        )

        return PaymentGatewayResult(
            gateway=self.gateway_name,
            payment=payment,
            gateway_reference=gateway_reference,
            gateway_status=payment.get("status") or "pending",
            checkout_action=checkout_action,
            provider_payload=provider_payload,
        )

    async def _apply_generic_fields(
        self,
        payment: dict[str, Any],
        gateway_reference: str | None,
        checkout_action: dict[str, Any],
        provider_payload: dict[str, Any],
    ) -> None:
        now = now_utc()
        payment_id = payment.get("_id")
        if not payment_id:
            return

        set_values = {
            "gateway": self.gateway_name,
            "gateway_reference": gateway_reference,
            "gateway_status": payment.get("status") or "pending",
            "checkout_action": checkout_action,
            "provider": {"name": self.gateway_name, "reference": gateway_reference},
            "provider_payload": provider_payload,
            "updated_at": now,
        }
        await get_collection("payments").update_one({"_id": payment_id}, {"$set": set_values})

        source = payment.get("source") or {}
        booking_collection = source.get("collection") or "bookings"
        booking_id = source.get("id")
        if booking_id:
            await get_collection(booking_collection).update_one(
                {"_id": booking_id},
                {
                    "$set": {
                        "payment.gateway": self.gateway_name,
                        "payment.gateway_reference": gateway_reference,
                        "payment.checkout_action": checkout_action,
                        "payment.redirect_url": checkout_action.get("redirect_url"),
                        "payment.snap_token": checkout_action.get("snap_token"),
                        "updated_at": now,
                    }
                },
            )

    async def sync_payment(self, payment: dict[str, Any]) -> dict[str, Any] | None:
        order_id = str((payment.get("midtrans") or {}).get("order_id") or "").strip()
        if not order_id:
            return None
        return await midtrans_service.get_transaction_status(order_id)

    def map_status(self, payload: dict[str, Any]) -> str:
        return midtrans_service.map_payment_status(payload)
