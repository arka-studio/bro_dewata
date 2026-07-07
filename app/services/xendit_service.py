from __future__ import annotations

from typing import Any

import httpx

from app.core.config import settings


class XenditAPIError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class XenditService:
    @property
    def configured(self) -> bool:
        return bool(str(settings.XENDIT_SECRET_KEY or "").strip())


xendit_service = XenditService()
