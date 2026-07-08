from __future__ import annotations

import base64
import hashlib
import logging
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class MidtransService:
    """Small Midtrans Snap + notification helper.

    Server key is only used on the backend. Client key is exposed only when the
    frontend needs Snap JS later.
    """

    def __init__(self) -> None:
        self.server_key = (settings.MIDTRANS_SERVER_KEY or "").strip()
        self.client_key = (settings.MIDTRANS_CLIENT_KEY or "").strip()
        self.is_production = bool(settings.MIDTRANS_IS_PRODUCTION)
        self.snap_base_url = (
            settings.MIDTRANS_SNAP_BASE_URL
            or ("https://app.midtrans.com" if self.is_production else "https://app.sandbox.midtrans.com")
        ).rstrip("/")
        self.api_base_url = (
            settings.MIDTRANS_API_BASE_URL
            or ("https://api.midtrans.com" if self.is_production else "https://api.sandbox.midtrans.com")
        ).rstrip("/")

    @property
    def configured(self) -> bool:
        return bool(self.server_key)

    def _auth_header(self) -> dict[str, str]:
        raw = f"{self.server_key}:".encode("utf-8")
        encoded = base64.b64encode(raw).decode("ascii")
        return {
            "Authorization": f"Basic {encoded}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    @staticmethod
    def normalize_amount(value: Any) -> int:
        amount = Decimal(str(value or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return int(amount)

    async def create_snap_transaction(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.configured:
            raise RuntimeError("MIDTRANS_SERVER_KEY is not configured")

        url = f"{self.snap_base_url}/snap/v1/transactions"
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(url, json=payload, headers=self._auth_header())
            try:
                data = response.json()
            except Exception:
                data = {"raw": response.text}
            if response.status_code >= 400:
                logger.error("Midtrans Snap error %s: %s", response.status_code, data)
                raise RuntimeError(f"Midtrans Snap error {response.status_code}: {data}")
            return data

    async def create_core_charge(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.configured:
            raise RuntimeError("MIDTRANS_SERVER_KEY is not configured")

        url = f"{self.api_base_url}/v2/charge"
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(url, json=payload, headers=self._auth_header())
            try:
                data = response.json()
            except Exception:
                data = {"raw": response.text}
            if response.status_code >= 400:
                logger.error("Midtrans Core API error %s: %s", response.status_code, data)
                raise RuntimeError(f"Midtrans Core API error {response.status_code}: {data}")
            return data

    async def get_transaction_status(self, order_id: str) -> dict[str, Any]:
        if not self.configured:
            raise RuntimeError("MIDTRANS_SERVER_KEY is not configured")
        url = f"{self.api_base_url}/v2/{order_id}/status"
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url, headers=self._auth_header())
            try:
                data = response.json()
            except Exception:
                data = {"raw": response.text}
            if response.status_code >= 400:
                raise RuntimeError(f"Midtrans status error {response.status_code}: {data}")
            return data

    def expected_signature(self, order_id: str, status_code: str, gross_amount: str) -> str:
        raw = f"{order_id}{status_code}{gross_amount}{self.server_key}"
        return hashlib.sha512(raw.encode("utf-8")).hexdigest()

    def verify_notification_signature(self, payload: dict[str, Any]) -> bool:
        if not self.configured:
            return False
        signature_key = str(payload.get("signature_key") or "")
        if not signature_key:
            return False
        order_id = str(payload.get("order_id") or "")
        status_code = str(payload.get("status_code") or "")
        gross_amount = str(payload.get("gross_amount") or "")
        expected = self.expected_signature(order_id, status_code, gross_amount)
        return expected == signature_key

    @staticmethod
    def map_payment_status(payload: dict[str, Any]) -> str:
        transaction_status = str(payload.get("transaction_status") or "").lower()
        fraud_status = str(payload.get("fraud_status") or "").lower()

        if transaction_status == "capture":
            return "paid" if fraud_status in ("", "accept") else "payment_review"
        if transaction_status == "settlement":
            return "paid"
        if transaction_status == "pending":
            return "pending"
        if transaction_status == "expire":
            return "expired"
        if transaction_status == "cancel":
            return "cancelled"
        if transaction_status == "deny":
            return "failed"
        if transaction_status == "refund":
            return "refunded"
        if transaction_status == "partial_refund":
            return "partial_refund"
        return "pending"


midtrans_service = MidtransService()
