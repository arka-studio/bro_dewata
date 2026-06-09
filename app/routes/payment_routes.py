from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.routes import admin_products
from app.services.midtrans_service import midtrans_service
from app.services.payment_service import (
    create_payment_for_booking,
    get_payment_by_code,
    get_payment_by_order_id,
    update_payment_from_midtrans_payload,
)

router = admin_products.router

templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


def _serialize_payment(payment: dict | None) -> dict | None:
    if not payment:
        return None
    copy = dict(payment)
    copy["_id"] = str(copy.get("_id"))
    source = dict(copy.get("source") or {})
    if source.get("id") is not None:
        source["id"] = str(source.get("id"))
    copy["source"] = source
    return copy


@router.get("/payments/{payment_code}", response_class=HTMLResponse, tags=["Payments"])
async def payment_status_page(request: Request, payment_code: str):
    payment = await get_payment_by_code(payment_code)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    return templates.TemplateResponse(
        "public/payment_status.html",
        {
            "request": request,
            "title": f"Payment {payment_code} - Bro Dewata",
            "description": "Complete or check your Bro Dewata payment status.",
            "payment": payment,
            "midtrans_client_key": settings.MIDTRANS_CLIENT_KEY,
            "is_production": settings.MIDTRANS_IS_PRODUCTION,
        },
    )


@router.get("/payments/finish", response_class=HTMLResponse, tags=["Payments"])
async def payment_finish(request: Request, order_id: str = ""):
    payment = await get_payment_by_order_id(order_id) if order_id else None
    return templates.TemplateResponse(
        "public/payment_return.html",
        {
            "request": request,
            "title": "Payment Finish - Bro Dewata",
            "description": "Your Bro Dewata payment is being processed.",
            "state": "finish",
            "payment": payment,
        },
    )


@router.get("/payments/unfinish", response_class=HTMLResponse, tags=["Payments"])
async def payment_unfinish(request: Request, order_id: str = ""):
    payment = await get_payment_by_order_id(order_id) if order_id else None
    return templates.TemplateResponse(
        "public/payment_return.html",
        {
            "request": request,
            "title": "Payment Pending - Bro Dewata",
            "description": "Your Bro Dewata payment is not completed yet.",
            "state": "unfinish",
            "payment": payment,
        },
    )


@router.get("/payments/error", response_class=HTMLResponse, tags=["Payments"])
async def payment_error(request: Request, order_id: str = ""):
    payment = await get_payment_by_order_id(order_id) if order_id else None
    return templates.TemplateResponse(
        "public/payment_return.html",
        {
            "request": request,
            "title": "Payment Error - Bro Dewata",
            "description": "Your Bro Dewata payment could not be completed.",
            "state": "error",
            "payment": payment,
        },
    )


@router.post("/api/payments/create", tags=["Payments"])
async def api_create_payment(request: Request):
    """Generic payment creator used by booking modules.

    This endpoint is intentionally generic so airport transfer, drop-off, rental,
    ready-made package, and custom package can all call the same contract later.
    """
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid payment payload") from exc

    required = ["module", "booking_id", "booking_code", "customer", "gross_amount"]
    missing = [field for field in required if payload.get(field) in (None, "")]
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing fields: {', '.join(missing)}")

    try:
        payment = await create_payment_for_booking(
            module=str(payload.get("module")),
            booking_id=str(payload.get("booking_id")),
            booking_code=str(payload.get("booking_code")),
            customer=payload.get("customer") or {},
            gross_amount=payload.get("gross_amount"),
            item_details=payload.get("item_details") or [],
            booking_collection=payload.get("booking_collection") or "bookings",
            payment_mode=payload.get("payment_mode") or "full_payment",
            metadata=payload.get("metadata") or {},
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return JSONResponse(
        {
            "ok": True,
            "payment": _serialize_payment(payment),
            "payment_code": payment.get("payment_code"),
            "payment_status_url": f"/payments/{payment.get('payment_code')}",
            "redirect_url": (payment.get("midtrans") or {}).get("redirect_url"),
            "snap_token": (payment.get("midtrans") or {}).get("snap_token"),
        }
    )


@router.post("/api/payments/midtrans/notification", tags=["Payments"])
async def midtrans_notification(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid Midtrans notification") from exc

    verified = midtrans_service.verify_notification_signature(payload)
    if not verified:
        raise HTTPException(status_code=403, detail="Invalid Midtrans signature")

    payment = await update_payment_from_midtrans_payload(payload, verified=verified)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    return JSONResponse({"ok": True, "payment_status": payment.get("status")})


@router.post("/api/payments/midtrans/sync/{payment_code}", tags=["Payments"])
async def sync_midtrans_payment(payment_code: str):
    payment = await get_payment_by_code(payment_code)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    order_id = ((payment.get("midtrans") or {}).get("order_id") or "").strip()
    if not order_id:
        raise HTTPException(status_code=422, detail="Payment has no Midtrans order_id")
    payload = await midtrans_service.get_transaction_status(order_id)
    updated = await update_payment_from_midtrans_payload(payload, verified=True)
    return JSONResponse({"ok": True, "payment": _serialize_payment(updated)})


@router.get("/api/payments/redirect/{payment_code}", tags=["Payments"])
async def redirect_to_payment(payment_code: str):
    payment = await get_payment_by_code(payment_code)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    redirect_url = (payment.get("midtrans") or {}).get("redirect_url")
    if not redirect_url:
        return RedirectResponse(url=f"/payments/{payment_code}")
    return RedirectResponse(url=redirect_url)
