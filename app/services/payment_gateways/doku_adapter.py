from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId

from app.core.config import settings
from app.core.database import get_collection
from app.services.doku import DokuAPIError, doku_checkout_client, doku_snap_client
from app.services.doku.status import map_doku_status
from app.services.payment_gateways.base import PaymentGatewayAdapter, PaymentGatewayContext, PaymentGatewayResult
from app.services.payment_index_migration import ensure_multi_gateway_payment_indexes
from app.services.payment_service import (
    attach_payment_to_booking,
    clean_phone,
    generate_payment_code,
    normalize_item_details,
    now_utc,
    public_base_url,
)

JAKARTA_TZ = timezone(timedelta(hours=7))
DEFAULT_DOKU_METHOD_CONFIG: dict[str, tuple[str, str]] = {
    "credit_card": ("checkout", "CREDIT_CARD"),
    "qris": ("snap_qris", "QRIS"),
    "gopay": ("snap_qris", "QRIS"),
    "ovo_qris": ("snap_qris", "QRIS"),
    "dana_qris": ("snap_qris", "QRIS"),
    "shopeepay": ("snap_qris", "QRIS"),
    "bca_va": ("snap_va", "VIRTUAL_ACCOUNT_BCA"),
    "bni_va": ("snap_va", "VIRTUAL_ACCOUNT_BNI"),
    "bri_va": ("snap_va", "VIRTUAL_ACCOUNT_BRI"),
    "mandiri_va": ("snap_va", "VIRTUAL_ACCOUNT_BANK_MANDIRI"),
}


def _amount(value: int | float) -> int:
    amount = int(round(float(value or 0)))
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero")
    return amount


def _invoice_number(payment_code: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9]", "", payment_code).upper()
    return ("BDW" + safe)[-30:]


def _partner_service_id(value: Any) -> str:
    stripped = str(value or "").strip()
    if not stripped:
        raise ValueError("DOKU partner service ID is required for Virtual Account")
    if len(stripped) > 8:
        raise ValueError("DOKU partner service ID must be at most 8 characters")
    return stripped.rjust(8)


def _customer_payload(customer: dict[str, Any]) -> dict[str, str]:
    name = str(customer.get("full_name") or customer.get("name") or "Bro Dewata Customer").strip()
    return {
        "name": name[:80],
        "email": str(customer.get("email") or "").strip()[:128],
        "phone": clean_phone(customer.get("phone") or customer.get("whatsapp"))[:32],
    }


def _response_payment(response: dict[str, Any]) -> dict[str, Any]:
    nested = response.get("response") or {}
    return (nested.get("payment") or response.get("payment") or {}) if isinstance(nested, dict) else {}


def _format_amount(amount: int) -> str:
    return f"{amount:.2f}"


def _expires(minutes: int | None = None) -> datetime:
    return now_utc() + timedelta(minutes=max(5, int(minutes or settings.DOKU_PAYMENT_EXPIRY_MINUTES or 30)))


def _iso_jakarta(value: datetime) -> str:
    return value.astimezone(JAKARTA_TZ).replace(microsecond=0).isoformat()


def _mode_and_channel(context: PaymentGatewayContext) -> tuple[str, str, dict[str, Any]]:
    doku = dict((context.method_config or {}).get("doku") or {})
    method = str(context.selected_payment_method or "").strip()
    fallback_mode, fallback_channel = DEFAULT_DOKU_METHOD_CONFIG.get(method, ("", ""))
    mode = str(doku.get("integration_mode") or fallback_mode).strip().lower()
    channel = str(doku.get("channel") or fallback_channel).strip().upper()
    if mode not in {"checkout", "snap_qris", "snap_va"}:
        raise ValueError("Unsupported DOKU integration mode")
    return mode, channel, doku


class DokuPaymentAdapter(PaymentGatewayAdapter):
    gateway_name = "doku"

    async def create_payment(self, context: PaymentGatewayContext) -> PaymentGatewayResult:
        await ensure_multi_gateway_payment_indexes()
        mode, channel, doku_config = _mode_and_channel(context)
        doku_config.setdefault("channel", channel)
        amount = _amount(context.gross_amount)
        payment_code = await generate_payment_code()
        invoice_number = _invoice_number(payment_code)
        expires_at = _expires(doku_config.get("expiry_minutes"))
        payment = self._payment_document(
            context,
            amount=amount,
            payment_code=payment_code,
            invoice_number=invoice_number,
            mode=mode,
            channel=channel,
            expires_at=expires_at,
        )
        inserted = await get_collection("payments").insert_one(payment)
        payment["_id"] = inserted.inserted_id

        try:
            if mode == "checkout":
                response, action, reference, provider_payload = await self._create_checkout(context, payment, doku_config)
            elif mode == "snap_qris":
                response, action, reference, provider_payload = await self._create_qris(context, payment, doku_config)
            else:
                response, action, reference, provider_payload = await self._create_va(context, payment, doku_config)
        except (DokuAPIError, ValueError, RuntimeError) as exc:
            await self._mark_error(payment, exc)
            raise RuntimeError(str(exc)) from exc

        provider_status = map_doku_status(response, current_status="pending", integration_mode=mode)
        values = {
            "gateway_reference": reference,
            "gateway_status": provider_status,
            "provider": {"name": self.gateway_name, "reference": reference},
            "checkout_action": action,
            "provider_payload": provider_payload,
            "status": provider_status,
            "doku.reference_no": provider_payload.get("reference_no"),
            "doku.partner_reference_no": provider_payload.get("partner_reference_no"),
            "doku.virtual_account_no": provider_payload.get("virtual_account_no"),
            "doku.customer_no": provider_payload.get("customer_no"),
            "doku.partner_service_id": provider_payload.get("partner_service_id"),
            "doku.raw_response": response,
            "updated_at": now_utc(),
        }
        await get_collection("payments").update_one({"_id": payment["_id"]}, {"$set": values})
        payment.update(
            {
                "gateway_reference": reference,
                "gateway_status": provider_status,
                "provider": values["provider"],
                "checkout_action": action,
                "provider_payload": provider_payload,
                "status": provider_status,
                "updated_at": values["updated_at"],
            }
        )
        payment["doku"].update(
            {
                "reference_no": provider_payload.get("reference_no"),
                "partner_reference_no": provider_payload.get("partner_reference_no"),
                "virtual_account_no": provider_payload.get("virtual_account_no"),
                "customer_no": provider_payload.get("customer_no"),
                "partner_service_id": provider_payload.get("partner_service_id"),
                "raw_response": response,
            }
        )
        await attach_payment_to_booking(
            booking_collection=context.booking_collection,
            booking_id=context.booking_id,
            payment=payment,
        )
        return PaymentGatewayResult(
            gateway=self.gateway_name,
            payment=payment,
            gateway_reference=reference,
            gateway_status=provider_status,
            checkout_action=action,
            provider_payload=provider_payload,
        )

    def _payment_document(
        self,
        context: PaymentGatewayContext,
        *,
        amount: int,
        payment_code: str,
        invoice_number: str,
        mode: str,
        channel: str,
        expires_at: datetime,
    ) -> dict[str, Any]:
        booking_reference = ObjectId(context.booking_id) if ObjectId.is_valid(str(context.booking_id)) else str(context.booking_id)
        now = now_utc()
        return {
            "payment_code": payment_code,
            "gateway": self.gateway_name,
            "gateway_reference": invoice_number,
            "gateway_status": "creating",
            "gateway_mode": "production" if settings.DOKU_IS_PRODUCTION else "sandbox",
            "provider": {"name": self.gateway_name, "reference": invoice_number},
            "checkout_action": {"type": "none"},
            "provider_payload": {},
            "source": {
                "type": "booking",
                "module": context.module,
                "collection": context.booking_collection,
                "id": booking_reference,
                "booking_code": context.booking_code,
            },
            "customer": context.customer,
            "currency": "IDR",
            "gross_amount": amount,
            "payable_amount": amount,
            "payment_mode": context.payment_mode,
            "item_details": normalize_item_details(context.item_details or [], amount),
            "selected_payment_method": context.selected_payment_method,
            "enabled_payments": [],
            "doku": {
                "integration_mode": mode,
                "channel": channel,
                "invoice_number": invoice_number,
                "reference_no": None,
                "partner_reference_no": None,
                "partner_service_id": None,
                "customer_no": None,
                "virtual_account_no": None,
                "raw_response": None,
                "raw_notifications": [],
                "webhook_fingerprints": [],
            },
            "status": "pending",
            "metadata": {
                **(context.metadata or {}),
                "payment_gateway": self.gateway_name,
                "payment_method_gateway": self.gateway_name,
            },
            "expires_at": expires_at,
            "paid_at": None,
            "created_at": now,
            "updated_at": now,
        }

    async def _create_checkout(
        self,
        context: PaymentGatewayContext,
        payment: dict[str, Any],
        config: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any], str, dict[str, Any]]:
        if not doku_checkout_client.configured:
            raise RuntimeError("DOKU Checkout credentials are not configured")
        customer = _customer_payload(context.customer)
        payment_code = str(payment["payment_code"])
        invoice = str(payment["doku"]["invoice_number"])
        callback = f"{public_base_url()}/payments/{payment_code}"
        payload: dict[str, Any] = {
            "order": {
                "amount": payment["gross_amount"],
                "invoice_number": invoice,
                "currency": "IDR",
                "callback_url": callback,
                "callback_url_result": callback,
                "auto_redirect": True,
                "line_items": [
                    {
                        "id": str(item.get("id") or "service")[:64],
                        "name": str(item.get("name") or "Bro Dewata Service")[:255],
                        "price": int(item.get("price") or 0),
                        "quantity": int(item.get("quantity") or 1),
                    }
                    for item in payment.get("item_details") or []
                ],
            },
            "payment": {
                "payment_method_types": [str(config.get("channel") or "CREDIT_CARD").upper()],
                "payment_due_date": int(config.get("expiry_minutes") or settings.DOKU_PAYMENT_EXPIRY_MINUTES or 30),
            },
            "customer": customer,
        }
        response = await doku_checkout_client.create_payment(payload)
        response_payment = _response_payment(response)
        url = str(response_payment.get("url") or "").strip()
        if not url:
            raise DokuAPIError("DOKU Checkout did not return a payment URL", payload=response)
        token_id = str(response_payment.get("token_id") or response_payment.get("tokenId") or invoice)
        action = {"type": "redirect", "url": url, "redirect_url": url}
        provider_payload = {
            "invoice_number": invoice,
            "reference_no": token_id,
            "payment_url": url,
            "request_payload": payload,
        }
        return response, action, token_id, provider_payload

    async def _create_qris(
        self,
        context: PaymentGatewayContext,
        payment: dict[str, Any],
        config: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any], str, dict[str, Any]]:
        if not doku_snap_client.configured:
            raise RuntimeError("DOKU SNAP credentials are not configured")
        merchant_id = str(config.get("merchant_id") or settings.DOKU_SNAP_MERCHANT_ID or "").strip()
        if not merchant_id:
            raise ValueError("DOKU merchant ID is required for QRIS")
        partner_reference = str(payment["doku"]["invoice_number"])
        payload = {
            "partnerReferenceNo": partner_reference,
            "amount": {"value": _format_amount(payment["gross_amount"]), "currency": "IDR"},
            "merchantId": merchant_id,
            "terminalId": str(config.get("terminal_id") or settings.DOKU_QRIS_TERMINAL_ID or "A01"),
            "validityPeriod": _iso_jakarta(payment["expires_at"]),
            "additionalInfo": {
                "postalCode": str(config.get("postal_code") or settings.DOKU_QRIS_POSTAL_CODE or "80361"),
                "feeType": str(config.get("fee_type") or settings.DOKU_QRIS_FEE_TYPE or "1"),
            },
        }
        response = await doku_snap_client.generate_qris(payload)
        qr_content = str(response.get("qrContent") or "").strip()
        if not qr_content:
            raise DokuAPIError("DOKU QRIS did not return QR content", payload=response)
        reference = str(response.get("referenceNo") or partner_reference)
        action = {
            "type": "present_to_customer",
            "presentation": "qris",
            "descriptor": "QRIS",
            "value": qr_content,
            "value_type": "qr_content",
            "values": [],
            "expires_at": payment["expires_at"],
        }
        provider_payload = {
            "reference_no": reference,
            "partner_reference_no": partner_reference,
            "merchant_id": merchant_id,
            "request_payload": payload,
        }
        return response, action, reference, provider_payload

    async def _create_va(
        self,
        context: PaymentGatewayContext,
        payment: dict[str, Any],
        config: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any], str, dict[str, Any]]:
        if not doku_snap_client.configured:
            raise RuntimeError("DOKU SNAP credentials are not configured")
        partner_service_id = _partner_service_id(config.get("partner_service_id"))
        customer_no = str(config.get("customer_no_prefix") or "").strip()
        if not customer_no:
            raise ValueError("DOKU VA customer number prefix is required")
        if len(customer_no) > 20:
            raise ValueError("DOKU VA customer number prefix must be at most 20 characters")
        va_no = f"{partner_service_id}{customer_no}"
        customer = _customer_payload(context.customer)
        channel = str(config.get("channel") or payment["doku"]["channel"]).strip().upper()
        payload = {
            "partnerServiceId": partner_service_id,
            "customerNo": customer_no,
            "virtualAccountNo": va_no,
            "virtualAccountName": customer["name"][:100],
            "virtualAccountEmail": customer["email"],
            "virtualAccountPhone": customer["phone"],
            "trxId": str(payment["doku"]["invoice_number"]),
            "totalAmount": {"value": _format_amount(payment["gross_amount"]), "currency": "IDR"},
            "virtualAccountTrxType": "C",
            "expiredDate": _iso_jakarta(payment["expires_at"]),
            "additionalInfo": {
                "channel": channel,
                "virtualAccountConfig": {
                    "reusableStatus": False,
                    "minAmount": _format_amount(payment["gross_amount"]),
                    "maxAmount": _format_amount(payment["gross_amount"]),
                },
            },
        }
        response = await doku_snap_client.create_virtual_account(payload)
        va_data = response.get("virtualAccountData") or {}
        returned_va = str(va_data.get("virtualAccountNo") or va_no)
        reference = str(va_data.get("trxId") or payment["doku"]["invoice_number"])
        bank_label = str((context.method_config or {}).get("label") or channel.replace("VIRTUAL_ACCOUNT_", "").replace("_", " "))
        values = [{"label": f"{bank_label} Number", "value": returned_va}]
        how_to_pay = (va_data.get("additionalInfo") or {}).get("howToPayPage")
        action = {
            "type": "present_to_customer",
            "presentation": "virtual_account",
            "descriptor": bank_label,
            "value": returned_va,
            "value_type": "text",
            "values": values,
            "expires_at": payment["expires_at"],
            "url": how_to_pay,
            "redirect_url": how_to_pay,
        }
        provider_payload = {
            "reference_no": reference,
            "partner_reference_no": str(payment["doku"]["invoice_number"]),
            "partner_service_id": partner_service_id,
            "customer_no": str(va_data.get("customerNo") or customer_no),
            "virtual_account_no": returned_va,
            "channel": channel,
            "request_payload": payload,
        }
        return response, action, reference, provider_payload

    async def _mark_error(self, payment: dict[str, Any], exc: Exception) -> None:
        error: dict[str, Any] = {"message": str(exc)}
        if isinstance(exc, DokuAPIError):
            error.update({"status_code": exc.status_code, "payload": exc.payload})
        await get_collection("payments").update_one(
            {"_id": payment["_id"]},
            {
                "$set": {
                    "status": "gateway_error",
                    "gateway_status": "gateway_error",
                    "doku.error": error,
                    "checkout_action": {"type": "none", "message": str(exc)},
                    "updated_at": now_utc(),
                }
            },
        )

    async def sync_payment(self, payment: dict[str, Any]) -> dict[str, Any] | None:
        doku = payment.get("doku") or {}
        mode = str(doku.get("integration_mode") or "").strip().lower()
        if mode == "checkout":
            invoice = str(doku.get("invoice_number") or "").strip()
            return await doku_checkout_client.get_status(invoice) if invoice else None
        if mode == "snap_qris":
            reference_no = str(doku.get("reference_no") or "").strip()
            partner_reference = str(doku.get("partner_reference_no") or doku.get("invoice_number") or "").strip()
            merchant_id = str((payment.get("provider_payload") or {}).get("merchant_id") or settings.DOKU_SNAP_MERCHANT_ID or "").strip()
            if not reference_no or not partner_reference or not merchant_id:
                return None
            return await doku_snap_client.query_qris(
                {
                    "originalReferenceNo": reference_no,
                    "originalPartnerReferenceNo": partner_reference,
                    "serviceCode": "47",
                    "merchantId": merchant_id,
                }
            )
        if mode == "snap_va":
            partner_service_id = str(doku.get("partner_service_id") or "")
            customer_no = str(doku.get("customer_no") or "")
            va_no = str(doku.get("virtual_account_no") or "")
            if not partner_service_id or not customer_no or not va_no:
                return None
            return await doku_snap_client.get_virtual_account_status(
                {
                    "partnerServiceId": partner_service_id,
                    "customerNo": customer_no,
                    "virtualAccountNo": va_no,
                    "paymentRequestId": str(doku.get("payment_request_id") or ""),
                    "additionalInfo": {"channel": str(doku.get("channel") or "")},
                }
            )
        return None

    def map_status(self, payload: dict[str, Any]) -> str:
        return map_doku_status(payload)
