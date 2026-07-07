from __future__ import annotations

import base64
from typing import Any

import httpx

from app.core.config import settings


class XenditAPIError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class XenditService:
    def __init__(self) -> None:
        self.secret_key = str(settings.XENDIT_SECRET_KEY or "").strip()
        self.base_url = str(settings.XENDIT_API_BASE_URL or "https://api.xendit.co").rstrip("/")
        path = str(settings.XENDIT_PAYMENT_REQUESTS_PATH or "/payment_requests").strip()
        self.payment_requests_path = path if path.startswith("/") else "/" + path

    @property
    def configured(self) -> bool:
        return bool(self.secret_key)

    def _headers(self) -> dict[str, str]:
        encoded = base64.b64encode(f"{self.secret_key}:".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {encoded}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        api_version = str(settings.XENDIT_API_VERSION or "").strip()
        if api_version:
            headers["api-version"] = api_version
        return headers

    async def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.configured:
            raise XenditAPIError("XENDIT_SECRET_KEY is not configured")

        try:
            async with httpx.AsyncClient(timeout=float(settings.XENDIT_TIMEOUT_SECONDS or 30.0)) as client:
                response = await client.request(
                    method,
                    f"{self.base_url}{path}",
                    json=payload,
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise XenditAPIError("Xendit request timed out") from exc
        except httpx.HTTPError as exc:
            raise XenditAPIError("Unable to connect to Xendit") from exc

        try:
            data: Any = response.json()
        except ValueError:
            data = {"raw": response.text}

        if response.status_code >= 400:
            message = "Xendit API request failed"
            if isinstance(data, dict):
                message = str(data.get("message") or data.get("error_code") or data.get("error") or message)
            raise XenditAPIError(message, status_code=response.status_code, payload=data)
        if not isinstance(data, dict):
            raise XenditAPIError("Xendit returned an invalid response", status_code=response.status_code, payload=data)
        return data

    async def create_payment_request(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", self.payment_requests_path, payload)

    async def get_payment_request(self, payment_request_id: str) -> dict[str, Any]:
        reference = str(payment_request_id or "").strip()
        if not reference:
            raise ValueError("payment_request_id is required")
        return await self._request("GET", f"{self.payment_requests_path}/{reference}")

    @staticmethod
    def map_payment_status(payload: dict[str, Any]) -> str:
        status = str(payload.get("status") or "").strip().upper()
        if status == "SUCCEEDED":
            return "paid"
        if status == "FAILED":
            return "failed"
        if status == "EXPIRED":
            return "expired"
        if status in {"CANCELED", "CANCELLED"}:
            return "cancelled"
        return "pending"


xendit_service = XenditService()
