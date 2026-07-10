from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import httpx

from app.core.config import settings
from app.services.doku.signatures import (
    build_non_snap_signature,
    build_snap_signature,
    build_snap_token_signature,
    compact_json_bytes,
    numeric_external_id,
    snap_timestamp,
    utc_timestamp,
)


class DokuAPIError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


def _remove_empty_optional_values(value: Any) -> Any:
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            normalized = _remove_empty_optional_values(item)
            if normalized is None or normalized == "" or normalized == {} or normalized == []:
                continue
            cleaned[str(key)] = normalized
        return cleaned
    if isinstance(value, list):
        return [
            normalized
            for item in value
            if (normalized := _remove_empty_optional_values(item)) is not None
            and normalized != ""
            and normalized != {}
            and normalized != []
        ]
    return value


class DokuCheckoutClient:
    checkout_path = "/checkout/v1/payment"

    @property
    def configured(self) -> bool:
        return bool(settings.DOKU_CHECKOUT_CLIENT_ID and settings.DOKU_CHECKOUT_SECRET_KEY)

    @property
    def base_url(self) -> str:
        return str(settings.DOKU_CHECKOUT_BASE_URL or "https://api-sandbox.doku.com").rstrip("/")

    async def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.configured:
            raise DokuAPIError("DOKU Checkout credentials are not configured")
        normalized_payload = _remove_empty_optional_values(payload) if payload is not None else None
        raw_body = compact_json_bytes(normalized_payload) if normalized_payload is not None else None
        request_id = str(uuid.uuid4())
        timestamp = utc_timestamp()
        signature = build_non_snap_signature(
            client_id=settings.DOKU_CHECKOUT_CLIENT_ID,
            request_id=request_id,
            request_timestamp=timestamp,
            request_target=path,
            secret_key=settings.DOKU_CHECKOUT_SECRET_KEY,
            raw_body=raw_body,
        )
        headers = {
            "Client-Id": settings.DOKU_CHECKOUT_CLIENT_ID,
            "Request-Id": request_id,
            "Request-Timestamp": timestamp,
            "Signature": signature,
            "Accept": "application/json",
        }
        if raw_body is not None:
            headers["Content-Type"] = "application/json"
        try:
            async with httpx.AsyncClient(timeout=settings.DOKU_TIMEOUT_SECONDS) as client:
                response = await client.request(
                    method.upper(),
                    f"{self.base_url}{path}",
                    headers=headers,
                    content=raw_body,
                )
        except httpx.HTTPError as exc:
            raise DokuAPIError(f"DOKU Checkout request failed: {exc}") from exc

        try:
            data = response.json()
        except ValueError:
            data = {"raw": response.text}
        if response.status_code >= 400:
            message = "DOKU Checkout rejected the request"
            if isinstance(data, dict):
                messages = data.get("message")
                if isinstance(messages, list) and messages:
                    message = "; ".join(str(item) for item in messages)
                else:
                    message = str(data.get("responseMessage") or data.get("error") or message)
            raise DokuAPIError(message, status_code=response.status_code, payload=data)
        return data if isinstance(data, dict) else {"data": data}

    async def create_payment(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", self.checkout_path, payload=payload)

    async def get_status(self, invoice_number: str) -> dict[str, Any]:
        return await self._request("GET", f"/orders/v1/status/{invoice_number}")


class DokuSnapClient:
    token_path = "/authorization/v1/access-token/b2b"
    qris_generate_path = "/snap-adapter/b2b/v1.0/qr/qr-mpm-generate"
    qris_query_path = "/snap-adapter/b2b/v1.0/qr/qr-mpm-query"
    va_create_path = "/virtual-accounts/bi-snap-va/v1.1/transfer-va/create-va"
    va_status_path = "/orders/v1.0/transfer-va/status"

    def __init__(self) -> None:
        self._token: str = ""
        self._token_expires_at: float = 0
        self._token_lock = asyncio.Lock()

    @property
    def client_secret(self) -> str:
        return str(settings.DOKU_SNAP_CLIENT_SECRET or settings.DOKU_CHECKOUT_SECRET_KEY or "").strip()

    @property
    def configured(self) -> bool:
        return bool(
            settings.DOKU_SNAP_CLIENT_ID
            and self.client_secret
            and (settings.DOKU_SNAP_PRIVATE_KEY or settings.DOKU_SNAP_PRIVATE_KEY_PATH)
        )

    @property
    def base_url(self) -> str:
        return str(settings.DOKU_SNAP_BASE_URL or "https://api-sandbox.doku.com").rstrip("/")

    async def get_access_token(self) -> str:
        if not self.configured:
            raise DokuAPIError("DOKU SNAP credentials are not configured")
        now = time.monotonic()
        if self._token and now < self._token_expires_at:
            return self._token
        async with self._token_lock:
            now = time.monotonic()
            if self._token and now < self._token_expires_at:
                return self._token

            timestamp = utc_timestamp()
            signature = build_snap_token_signature(
                client_id=settings.DOKU_SNAP_CLIENT_ID,
                request_timestamp=timestamp,
                private_key_inline=settings.DOKU_SNAP_PRIVATE_KEY,
                private_key_path=settings.DOKU_SNAP_PRIVATE_KEY_PATH,
            )
            raw_body = compact_json_bytes({"grantType": "client_credentials"})
            headers = {
                "X-CLIENT-KEY": settings.DOKU_SNAP_CLIENT_ID,
                "X-TIMESTAMP": timestamp,
                "X-SIGNATURE": signature,
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            try:
                async with httpx.AsyncClient(timeout=settings.DOKU_TIMEOUT_SECONDS) as client:
                    response = await client.post(
                        f"{self.base_url}{self.token_path}", headers=headers, content=raw_body
                    )
            except httpx.HTTPError as exc:
                raise DokuAPIError(f"DOKU SNAP token request failed: {exc}") from exc

            try:
                data = response.json()
            except ValueError:
                data = {"raw": response.text}
            token = str((data or {}).get("accessToken") or "")
            if response.status_code >= 400 or not token:
                message = str((data or {}).get("responseMessage") or "Unable to obtain DOKU SNAP token")
                raise DokuAPIError(message, status_code=response.status_code, payload=data)
            expires_in = int((data or {}).get("expiresIn") or 900)
            self._token = token
            self._token_expires_at = time.monotonic() + max(30, expires_in - 60)
            return token

    async def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any],
        *,
        channel_id: str = "H2H",
    ) -> dict[str, Any]:
        access_token = await self.get_access_token()
        normalized_payload = _remove_empty_optional_values(payload)
        raw_body = compact_json_bytes(normalized_payload)
        timestamp = snap_timestamp()
        external_id = numeric_external_id()
        signature = build_snap_signature(
            http_method=method,
            endpoint_path=path,
            access_token=access_token,
            request_timestamp=timestamp,
            client_secret=self.client_secret,
            raw_body=raw_body,
        )
        headers = {
            "X-PARTNER-ID": settings.DOKU_SNAP_CLIENT_ID,
            "X-EXTERNAL-ID": external_id,
            "X-TIMESTAMP": timestamp,
            "X-SIGNATURE": signature,
            "Authorization": f"Bearer {access_token}",
            "CHANNEL-ID": channel_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=settings.DOKU_TIMEOUT_SECONDS) as client:
                response = await client.request(
                    method.upper(), f"{self.base_url}{path}", headers=headers, content=raw_body
                )
        except httpx.HTTPError as exc:
            raise DokuAPIError(f"DOKU SNAP request failed: {exc}") from exc

        try:
            data = response.json()
        except ValueError:
            data = {"raw": response.text}
        response_code = str((data or {}).get("responseCode") or "")
        if response.status_code >= 400 or (response_code and not response_code.startswith("200")):
            message = str((data or {}).get("responseMessage") or "DOKU SNAP rejected the request")
            raise DokuAPIError(message, status_code=response.status_code, payload=data)
        if isinstance(data, dict):
            data.setdefault("_request_external_id", external_id)
            return data
        return {"data": data, "_request_external_id": external_id}

    async def generate_qris(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self.request("POST", self.qris_generate_path, payload)

    async def query_qris(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self.request("POST", self.qris_query_path, payload)

    async def create_virtual_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self.request("POST", self.va_create_path, payload)

    async def get_virtual_account_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self.request("POST", self.va_status_path, payload)


doku_checkout_client = DokuCheckoutClient()
doku_snap_client = DokuSnapClient()
