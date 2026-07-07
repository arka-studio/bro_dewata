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

        configured_path = str(settings.XENDIT_PAYMENT_REQUESTS_PATH or "/v3/payment_requests").strip()
        if not configured_path.startswith("/"):
            configured_path = "/" + configured_path

        # Older Bro Dewata env files used /payment_requests. The current
        # Payments API endpoint is /v3/payment_requests, so upgrade that
        # legacy value automatically to avoid requiring a manual env edit.
        if configured_path == "/payment_requests":
            configured_path = "/v3/payment_requests"

        self.payment_requests_path = configured_path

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
        api_version = str(settings.XENDIT_API_VERSION or "2024-11-11").strip()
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

    @staticmethod
    def normalize_checkout_action(payload: dict[str, Any]) -> dict[str, Any]:
        actions = [item for item in (payload.get("actions") or []) if isinstance(item, dict)]
        expires_at = payload.get("expires_at") or (payload.get("channel_properties") or {}).get("expires_at")

        redirects = [item for item in actions if str(item.get("type") or "").upper() == "REDIRECT_CUSTOMER"]
        if redirects:
            priority = {"WEB_URL": 0, "MOBILE_WEB_URL": 1, "DEEPLINK": 2}
            selected = sorted(
                redirects,
                key=lambda item: priority.get(str(item.get("descriptor") or "").upper(), 99),
            )[0]
            url = selected.get("value") or selected.get("url")
            return {
                "type": "redirect",
                "url": url,
                "redirect_url": url,
                "descriptor": selected.get("descriptor"),
                "expires_at": expires_at,
                "actions": actions,
            }

        presented = [item for item in actions if str(item.get("type") or "").upper() == "PRESENT_TO_CUSTOMER"]
        if presented:
            selected = presented[0]
            return {
                "type": "present_to_customer",
                "value": selected.get("value"),
                "descriptor": selected.get("descriptor"),
                "expires_at": expires_at,
                "actions": actions,
            }

        return {"type": "none", "expires_at": expires_at, "actions": actions}


xendit_service = XenditService()
