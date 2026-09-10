from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_products
from app.routes.payment_routes import (
    _booking_summary,
    _find_reusable_payment,
    _get_booking_or_404,
    _payment_amount,
    _payment_item_details,
    _serialize_payment,
)
from app.services.payment_method_config_service import (
    get_active_payment_method_groups,
    get_active_payment_method_map,
)
from app.services.payment_profile_service import (
    allowed_payment_method_ids,
    payment_profile_for_booking,
)
from app.services.payment_service import create_payment_for_booking

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


@router.get("/bookings/{booking_id}/payment-method", response_class=HTMLResponse, tags=["Payments"])
async def db_payment_method_page(request: Request, booking_id: str):
    booking_oid, booking = await _get_booking_or_404(booking_id)
    total_amount = _payment_amount(booking)
    if total_amount <= 0:
        raise HTTPException(status_code=422, detail="Booking amount is not ready")

    latest_payment = await get_collection("payments").find_one(
        {"source.collection": "bookings", "source.id": booking_oid},
        sort=[("created_at", -1)],
    )
    groups = await get_active_payment_method_groups()
    payment_profile = payment_profile_for_booking(booking)

    # Freeze the profile the first time the customer reaches payment selection.
    # Later edits to the customer profile cannot change this booking's payment
    # eligibility.
    if not booking.get("payment_profile"):
        snapshot = {
            "payment_profile": payment_profile["profile"],
            "payment_profile_source": payment_profile["source"],
            "payment_country": payment_profile["country"],
            "whatsapp_country_code": payment_profile["whatsapp_country_code"],
        }
        await get_collection("bookings").update_one(
            {"_id": booking_oid},
            {"$set": snapshot},
        )
        booking.update(snapshot)

    allowed_ids = allowed_payment_method_ids(payment_profile["profile"])
    groups = [
        {
            **group,
            "methods": [m for m in group.get("methods") or [] if m.get("id") in allowed_ids],
        }
        for group in groups
    ]
    groups = [group for group in groups if group["methods"]]

    return templates.TemplateResponse(
        "public/payment_method_selection.html",
        {
            "request": request,
            "title": "Choose Payment Method - Bro Dewata",
            "description": "Choose one payment method before continuing to secure checkout.",
            "booking": booking,
            "booking_id": str(booking_oid),
            "booking_summary": _booking_summary(booking),
            "total_amount": total_amount,
            "payment_method_groups": groups,
            "payment_methods": [m for g in groups for m in g.get("methods") or []],
            "latest_payment": latest_payment,
            "payment_profile": payment_profile["profile"],
            "payment_profile_country": payment_profile["country"],
            "payment_profile_whatsapp_country_code": payment_profile["whatsapp_country_code"],
            "midtrans_client_key": settings.MIDTRANS_CLIENT_KEY,
            "is_production": settings.MIDTRANS_IS_PRODUCTION,
        },
    )


@router.post("/api/bookings/{booking_id}/snap-token", tags=["Payments"])
async def db_booking_snap_token(booking_id: str, request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid payment method payload") from exc

    method_id = str(payload.get("payment_method") or "").strip()
    method = (await get_active_payment_method_map()).get(method_id)
    if not method:
        raise HTTPException(status_code=422, detail="Unsupported or disabled payment method")

    booking_oid, booking = await _get_booking_or_404(booking_id)
    payment_profile = payment_profile_for_booking(booking)
    if method_id not in allowed_payment_method_ids(payment_profile["profile"]):
        raise HTTPException(status_code=422, detail="Payment method is not available for this customer")

    if method.get("gateway") != "midtrans":
        raise HTTPException(status_code=422, detail="This payment method is not routed to Midtrans yet")

    enabled_payments = method.get("enabled_payments") or []
    if not enabled_payments:
        raise HTTPException(status_code=422, detail="Missing Midtrans enabled_payments config")

    if booking.get("payment_status") == "paid":
        raise HTTPException(status_code=409, detail="This booking is already paid")

    total_amount = _payment_amount(booking)
    if total_amount <= 0:
        raise HTTPException(status_code=422, detail="Booking amount is not ready")

    reusable_payment = await _find_reusable_payment(booking_oid, method_id)
    if reusable_payment:
        midtrans = reusable_payment.get("midtrans") or {}
        order_id = midtrans.get("order_id")
        return JSONResponse(
            {
                "ok": True,
                "reused": True,
                "payment": _serialize_payment(reusable_payment),
                "payment_code": reusable_payment.get("payment_code"),
                "payment_status_url": f"/payments/{reusable_payment.get('payment_code')}",
                "snap_token": midtrans.get("snap_token"),
                "redirect_url": midtrans.get("redirect_url"),
                "order_id": order_id,
                "enabled_payments": enabled_payments,
                "selected_payment_method": method_id,
                "finish_url": f"/payments/finish?order_id={order_id}",
                "unfinish_url": f"/payments/unfinish?order_id={order_id}",
                "error_url": f"/payments/error?order_id={order_id}",
            }
        )

    payment = await create_payment_for_booking(
        module=str(booking.get("service_type") or "booking"),
        booking_id=booking_oid,
        booking_code=str(booking.get("booking_code") or ""),
        customer=booking.get("customer") or {},
        gross_amount=total_amount,
        item_details=_payment_item_details(booking, total_amount),
        booking_collection="bookings",
        payment_mode="full_payment",
        metadata={"selected_payment_method": method_id},
        enabled_payments=enabled_payments,
        selected_payment_method=method_id,
    )

    midtrans = payment.get("midtrans") or {}
    snap_token = midtrans.get("snap_token")
    order_id = midtrans.get("order_id")
    if not snap_token:
        raise HTTPException(status_code=503, detail=midtrans.get("error") or "Secure checkout token is not available")

    return JSONResponse(
        {
            "ok": True,
            "reused": False,
            "payment": _serialize_payment(payment),
            "payment_code": payment.get("payment_code"),
            "payment_status_url": f"/payments/{payment.get('payment_code')}",
            "snap_token": snap_token,
            "redirect_url": midtrans.get("redirect_url"),
            "order_id": order_id,
            "enabled_payments": enabled_payments,
            "selected_payment_method": method_id,
            "finish_url": f"/payments/finish?order_id={order_id}",
            "unfinish_url": f"/payments/unfinish?order_id={order_id}",
            "error_url": f"/payments/error?order_id={order_id}",
        }
    )


def _make_routes_win() -> None:
    names = {"db_payment_method_page", "db_booking_snap_token"}
    keys = {
        ("/bookings/{booking_id}/payment-method", ("GET",)),
        ("/api/bookings/{booking_id}/snap-token", ("POST",)),
    }
    new_routes = []
    old_routes = []
    seen = set()

    for route in router.routes:
        endpoint_name = getattr(getattr(route, "endpoint", None), "__name__", "")
        path = getattr(route, "path", None)
        methods = tuple(sorted(getattr(route, "methods", []) or []))
        if endpoint_name in names:
            if endpoint_name not in seen:
                new_routes.append(route)
                seen.add(endpoint_name)
            continue
        if (path, methods) in keys:
            continue
        old_routes.append(route)

    router.routes = [*new_routes, *old_routes]


_make_routes_win()
