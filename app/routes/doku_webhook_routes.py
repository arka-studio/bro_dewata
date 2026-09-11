from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.routes import admin_products
from app.services.doku.inbound_token_service import (
    issue_inbound_snap_token,
    validate_inbound_snap_token,
)
from app.services.doku.signatures import (
    verify_non_snap_signature,
    verify_snap_signature,
    verify_snap_token_signature,
)
from app.services.doku.webhook_service import (
    process_doku_webhook,
    safe_webhook_headers,
    va_success_response,
)
from app.services.payment_index_migration import ensure_multi_gateway_payment_indexes

router = admin_products.router
MAX_TIMESTAMP_SKEW_SECONDS = 300


def _validate_timestamp(value: str) -> None:
    text = str(value or "").strip()
    if not text:
        raise HTTPException(status_code=401, detail="Missing DOKU timestamp")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        skew = abs((datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds())
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid DOKU timestamp") from exc
    if skew > MAX_TIMESTAMP_SKEW_SECONDS:
        raise HTTPException(status_code=401, detail="Expired DOKU timestamp")


def _snap_client_secret() -> str:
    return str(settings.DOKU_SNAP_CLIENT_SECRET or settings.DOKU_CHECKOUT_SECRET_KEY or "").strip()


def _verify_non_snap(request: Request, raw_body: bytes) -> str:
    client_id = str(request.headers.get("client-id") or "").strip()
    expected_client = str(settings.DOKU_CHECKOUT_CLIENT_ID or "").strip()
    if not expected_client or not secrets.compare_digest(client_id, expected_client):
        raise HTTPException(status_code=401, detail="Invalid DOKU client ID")
    request_id = str(request.headers.get("request-id") or "").strip()
    timestamp = str(request.headers.get("request-timestamp") or "").strip()
    signature = str(request.headers.get("signature") or "").strip()
    if not request_id or not timestamp or not signature:
        raise HTTPException(status_code=401, detail="Missing DOKU signature headers")
    _validate_timestamp(timestamp)
    if not verify_non_snap_signature(
        received_signature=signature,
        client_id=client_id,
        request_id=request_id,
        request_timestamp=timestamp,
        request_target=request.url.path,
        secret_key=settings.DOKU_CHECKOUT_SECRET_KEY,
        raw_body=raw_body,
    ):
        raise HTTPException(status_code=401, detail="Invalid DOKU signature")
    return request_id


async def _verify_snap(request: Request, raw_body: bytes) -> str:
    partner_id = str(request.headers.get("x-partner-id") or "").strip()
    if not partner_id:
        raise HTTPException(status_code=401, detail="Missing DOKU partner ID")
    expected_partner = str(settings.DOKU_SNAP_NOTIFICATION_PARTNER_ID or "").strip()
    if expected_partner and not secrets.compare_digest(partner_id, expected_partner):
        raise HTTPException(status_code=401, detail="Invalid DOKU notification partner ID")

    external_id = str(request.headers.get("x-external-id") or "").strip()
    timestamp = str(request.headers.get("x-timestamp") or "").strip()
    signature = str(request.headers.get("x-signature") or "").strip()
    authorization = str(request.headers.get("authorization") or "").strip()
    access_token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    if not external_id or not timestamp or not signature or not access_token:
        raise HTTPException(status_code=401, detail="Missing DOKU SNAP signature headers")
    _validate_timestamp(timestamp)
    if not await validate_inbound_snap_token(token=access_token, partner_id=partner_id):
        raise HTTPException(status_code=401, detail="Invalid or expired DOKU SNAP access token")
    secret_key = _snap_client_secret()
    if not secret_key:
        raise HTTPException(status_code=503, detail="DOKU SNAP Secret Key is not configured")
    if not verify_snap_signature(
        received_signature=signature,
        http_method=request.method,
        endpoint_path=request.url.path,
        access_token=access_token,
        request_timestamp=timestamp,
        client_secret=secret_key,
        raw_body=raw_body,
    ):
        raise HTTPException(status_code=401, detail="Invalid DOKU SNAP signature")
    return external_id


@router.post("/api/payments/doku/snap/access-token/b2b", tags=["Payments"])
async def doku_snap_inbound_access_token(request: Request):
    await ensure_multi_gateway_payment_indexes()
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid DOKU token payload") from exc
    if not isinstance(payload, dict) or payload.get("grantType") != "client_credentials":
        return JSONResponse(
            {"responseCode": "4007302", "responseMessage": "Invalid Mandatory Field grantType"},
            status_code=400,
        )

    client_key = str(request.headers.get("x-client-key") or "").strip()
    timestamp = str(request.headers.get("x-timestamp") or "").strip()
    signature = str(request.headers.get("x-signature") or "").strip()
    if not client_key or not timestamp or not signature:
        return JSONResponse(
            {"responseCode": "4017300", "responseMessage": "Unauthorized. Missing Signature Header"},
            status_code=401,
        )
    expected_partner = str(settings.DOKU_SNAP_NOTIFICATION_PARTNER_ID or "").strip()
    if expected_partner and not secrets.compare_digest(client_key, expected_partner):
        return JSONResponse(
            {"responseCode": "4017300", "responseMessage": "Unauthorized. Unknown Client"},
            status_code=401,
        )
    try:
        _validate_timestamp(timestamp)
        valid_signature = verify_snap_token_signature(
            received_signature=signature,
            client_id=client_key,
            request_timestamp=timestamp,
            doku_public_key_inline=settings.DOKU_SNAP_DOKU_PUBLIC_KEY,
            doku_public_key_path=settings.DOKU_SNAP_DOKU_PUBLIC_KEY_PATH,
        )
    except HTTPException:
        valid_signature = False
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not valid_signature:
        return JSONResponse(
            {"responseCode": "4017300", "responseMessage": "Unauthorized. Signature"},
            status_code=401,
        )

    token = await issue_inbound_snap_token(doku_client_key=client_key)
    return JSONResponse(
        {
            "responseCode": "2007300",
            "responseMessage": "Successful",
            "accessToken": token["access_token"],
            "tokenType": token["token_type"],
            "expiresIn": token["expires_in"],
            "additionalInfo": {},
        }
    )


@router.post("/api/payments/doku/webhook", tags=["Payments"])
async def doku_payment_webhook(request: Request):
    await ensure_multi_gateway_payment_indexes()
    raw_body = await request.body()
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid DOKU webhook payload") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid DOKU webhook payload")

    if request.headers.get("client-id"):
        request_id = _verify_non_snap(request, raw_body)
    elif request.headers.get("x-signature"):
        request_id = await _verify_snap(request, raw_body)
    else:
        raise HTTPException(status_code=401, detail="Missing DOKU signature")

    try:
        result = await process_doku_webhook(
            payload,
            raw_body=raw_body,
            request_id=request_id,
            headers=safe_webhook_headers(request.headers),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if payload.get("virtualAccountData") or payload.get("virtualAccountNo"):
        response = va_success_response(payload)
        response["broDewata"] = {key: value for key, value in result.items() if key != "payment"}
        return JSONResponse(response)
    return JSONResponse({"ok": True, **{key: value for key, value in result.items() if key != "payment"}})


@router.post("/api/payments/doku/expired", tags=["Payments"])
async def doku_expired_notification(request: Request):
    """Handle DOKU Checkout Expired Notification without changing existing webhook flow."""
    await ensure_multi_gateway_payment_indexes()
    raw_body = await request.body()
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid DOKU expired notification payload") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid DOKU expired notification payload")

    # Expired Notification is a Checkout notification, so use the existing
    # non-SNAP DOKU authentication/signature implementation. The signature
    # target naturally includes this endpoint path.
    if not request.headers.get("client-id"):
        raise HTTPException(status_code=401, detail="Missing DOKU client ID")
    request_id = _verify_non_snap(request, raw_body)

    try:
        result = await process_doku_webhook(
            payload,
            raw_body=raw_body,
            request_id=request_id,
            headers=safe_webhook_headers(request.headers),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return JSONResponse(
        {
            "ok": True,
            **{key: value for key, value in result.items() if key != "payment"},
        }
    )
