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

    @property
    def configured(self) -> bool:
        return bool(self.secret_key)

    def _headers(self) -> dict[str, str]:
        encoded = base64.b64encode(f"{self.secret_key}:".encode("utf-8")).decode("ascii")
        return {
            "Authorization": f"Basic {encoded}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }


xendit_service = XenditService()
