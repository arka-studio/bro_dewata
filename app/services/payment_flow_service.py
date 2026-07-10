from __future__ import annotations

from typing import Any

from app.services.payment_gateways.base import PaymentGatewayContext, PaymentGatewayResult
from app.services.payment_gateways.doku_adapter import DokuPaymentAdapter
from app.services.payment_gateways.midtrans_adapter import MidtransPaymentAdapter
from app.services.payment_gateways.xendit_adapter import XenditPaymentAdapter
from app.services.payment_method_config_service import get_payment_method

ADAPTERS = {
    "midtrans": MidtransPaymentAdapter(),
    "xendit": XenditPaymentAdapter(),
    "doku": DokuPaymentAdapter(),
}


def build_checkout_response(result: PaymentGatewayResult) -> dict[str, Any]:
    payment = result.payment
    action = result.checkout_action or payment.get("checkout_action") or {}
    midtrans = payment.get("midtrans") or {}
    gateway_reference = result.gateway_reference or payment.get("gateway_reference")
    order_id = midtrans.get("order_id") or gateway_reference
    payment_code = payment.get("payment_code")
    return {
        "ok": True,
        "gateway": result.gateway,
        "gateway_reference": gateway_reference,
        "gateway_status": result.gateway_status,
        "payment": payment,
        "payment_code": payment_code,
        "payment_status_url": "/payments/" + str(payment_code),
        "checkout_action": action,
        "snap_token": action.get("snap_token") or midtrans.get("snap_token"),
        "redirect_url": action.get("redirect_url") or action.get("url") or midtrans.get("redirect_url"),
        "order_id": order_id,
        "enabled_payments": action.get("enabled_payments") or payment.get("enabled_payments") or [],
        "selected_payment_method": payment.get("selected_payment_method"),
        "finish_url": "/payments/finish?order_id=" + str(order_id),
        "unfinish_url": "/payments/unfinish?order_id=" + str(order_id),
        "error_url": "/payments/error?order_id=" + str(order_id),
    }


async def create_booking_checkout(
    *,
    module: str,
    booking_id: Any,
    booking_code: str,
    customer: dict[str, Any],
    gross_amount: int | float,
    item_details: list[dict[str, Any]],
    method_id: str,
    booking_collection: str = "bookings",
    payment_mode: str = "full_payment",
    metadata: dict[str, Any] | None = None,
) -> PaymentGatewayResult:
    method_config = await get_payment_method(method_id, active_only=True)
    if not method_config:
        raise ValueError("Unsupported or disabled payment method")

    adapter_name = str(method_config.get("gateway") or "midtrans").strip().lower()
    adapter = ADAPTERS.get(adapter_name)
    if not adapter:
        raise RuntimeError("Selected payment gateway is not available yet")

    context = PaymentGatewayContext(
        module=module,
        booking_id=booking_id,
        booking_code=booking_code,
        customer=customer,
        gross_amount=gross_amount,
        item_details=item_details,
        booking_collection=booking_collection,
        payment_mode=payment_mode,
        metadata={**(metadata or {}), "selected_payment_method": method_id},
        selected_payment_method=method_id,
        method_config=method_config,
    )
    return await adapter.create_payment(context)
