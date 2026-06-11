import logging
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from app.routes import admin_products

router = admin_products.router
logger = logging.getLogger(__name__)

SENSITIVE_KEYS = {"key", "api_key", "apikey", "token", "secret", "password", "authorization"}


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        safe = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_KEYS:
                safe[key] = "[REDACTED]"
            else:
                safe[key] = _redact(item)
        return safe
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return value.replace("key=", "key=[REDACTED]&original_key_param_removed=") if "key=" in value.lower() else value
    return value


@router.post("/api/client-error-log", tags=["Debug"])
async def client_error_log(request: Request):
    """Receive browser-side errors and print them to server/Vercel terminal logs.

    This is intentionally lightweight and does not store anything in database.
    API keys and sensitive fields are redacted before logging.
    """
    try:
        payload = await request.json()
    except Exception:
        payload = {"message": "Invalid JSON payload from browser client logger."}

    safe_payload = _redact(payload)

    logger.error(
        "[CLIENT ERROR LOG] source=%s code=%s path=%s message=%s payload=%s",
        safe_payload.get("source"),
        safe_payload.get("code"),
        safe_payload.get("page_path"),
        safe_payload.get("message"),
        safe_payload,
    )

    return JSONResponse({"ok": True})
