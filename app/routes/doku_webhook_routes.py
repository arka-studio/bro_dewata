from __future__ import annotations

import secrets

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.routes import admin_products
from app.services.doku.signatures import verify_non_snap_signature, verify_snap_signature
from app.services.doku.webhook_service import (
    process_doku_webhook,
    safe_webhook_headers,
    va_success_response,
)
from app.services.payment_index_migration import ensure_multi_gateway_payment_indexes

router = admin_products.router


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


def _verify_snap(request: Request, raw_body: bytes) -> str:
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
    if not verify_snap_signature(
        received_signature=signature,
        http_method=request.method,
        endpoint_path=request.url.path,
        access_token=access_token,
        request_timestamp=timestamp,
        client_secret=settings.DOKU_SNAP_CLIENT_SECRET,
        raw_body=raw_body,
    ):
        raise HTTPException(status_code=401, detail="Invalid DOKU SNAP signature")
    return external_id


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
        request_id = _verify_snap(request, raw_body)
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
