from __future__ import annotations

import logging

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from app.routes import admin_products
from app.routes.payment_routes import (
    _find_reusable_payment,
    _get_booking_or_404,
    _json_safe,
    _payment_amount,
    _payment_item_details,
    _serialize_payment,
)
from app.services.airport_transfer_pricing import AirportTransferPricingService
from app.services.payment_flow_service import build_checkout_response, create_booking_checkout
from app.services.payment_method_config_service import get_payment_method
from app.services.payment_profile_service import (
    allowed_payment_method_ids,
    payment_profile_for_booking,
)

router = admin_products.router
logger = logging.getLogger(__name__)


def _existing_response(payment: dict, method_config: dict) -> dict:
    midtrans = payment.get("midtrans") or {}
    action = payment.get("checkout_action") or {}
    enabled = method_config.get("enabled_payments") or payment.get("enabled_payments") or []
    order_id = midtrans.get("order_id") or payment.get("gateway_reference")
    if not action:
        action = {
            "type": "midtrans_snap",
            "snap_token": midtrans.get("snap_token"),
            "redirect_url": midtrans.get("redirect_url"),
            "enabled_payments": enabled,
        }
    return _json_safe(
        {
            "ok": True,
            "reused": True,
            "gateway": payment.get("gateway") or method_config.get("gateway") or "midtrans",
            "gateway_reference": payment.get("gateway_reference") or order_id,
            "gateway_status": payment.get("gateway_status") or payment.get("status"),
            "payment": _serialize_payment(payment),
            "payment_code": payment.get("payment_code"),
            "payment_status_url": "/payments/" + str(payment.get("payment_code")),
            "checkout_action": action,
            "snap_token": action.get("snap_token") or midtrans.get("snap_token"),
            "redirect_url": action.get("redirect_url") or action.get("url") or midtrans.get("redirect_url"),
            "order_id": order_id,
            "enabled_payments": enabled,
            "selected_payment_method": payment.get("selected_payment_method"),
            "finish_url": "/payments/finish?order_id=" + str(order_id),
            "unfinish_url": "/payments/unfinish?order_id=" + str(order_id),
            "error_url": "/payments/error?order_id=" + str(order_id),
        }
    )


async def _authoritative_booking_amount(booking: dict) -> int:
    """Recalculate transport pricing from the stored route and DB tier.

    The browser's pricing.total_estimate is never used as the payment authority
    for airport transfers. Existing rental/other service pricing flows remain
    unchanged until their own pricing validators are introduced.
    """
    service_type = str(booking.get("service_type") or "").strip()
    if service_type != "airport_transfer":
        return _payment_amount(booking)

    route = booking.get("route") or {}
    selected_vehicle = booking.get("selected_vehicle") or {}
    try:
        distance_meters = int(round(float(route.get("distance_meters") or 0)))
    except (TypeError, ValueError):
        distance_meters = 0
    if distance_meters <= 0:
        raise HTTPException(status_code=422, detail="Booking route distance is not ready")

    tier_id = str(
        selected_vehicle.get("id")
        or selected_vehicle.get("tier_id")
        or selected_vehicle.get("tier")
        or ""
    ).strip()
    if not tier_id:
        raise HTTPException(status_code=422, detail="Selected vehicle tier is missing")

    tiers = await AirportTransferPricingService.get_active_tiers()
    tier = next(
        (
            item
            for item in tiers
            if str(item.get("id") or item.get("id_slug") or item.get("_id") or "").strip().lower()
            in {tier_id.lower(), "standart" if tier_id.lower() == "standard" else tier_id.lower()}
        ),
        None,
    )
    if not tier:
        raise HTTPException(status_code=422, detail="Selected vehicle tier is no longer available")

    has_restaurant_stop = any(
        isinstance(stop, dict) and str(stop.get("category") or "").strip().lower() == "restaurant"
        for stop in (booking.get("selected_stops") or [])
    )
    breakdown = AirportTransferPricingService.calculate_price_breakdown(
        tier=tier,
        distance_meters=distance_meters,
        has_restaurant_stop=has_restaurant_stop,
    )
    amount = int(round(float(breakdown.get("total") or 0)))
    if amount <= 0:
        raise HTTPException(status_code=422, detail="Booking amount is not ready")
    return amount


async def _create_payload(booking_id: str, request: Request) -> dict:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid payment method payload") from exc

    method_id = str(payload.get("payment_method") or "").strip()
    method_config = await get_payment_method(method_id, active_only=True)
    if not method_config:
        logger.warning("Payment intent rejected: booking=%s method=%s reason=unsupported_or_disabled", booking_id, method_id)
        raise HTTPException(status_code=422, detail="Unsupported or disabled payment method")

    booking_oid, booking = await _get_booking_or_404(booking_id)
    payment_profile = payment_profile_for_booking(booking)
    if method_id not in allowed_payment_method_ids(payment_profile["profile"]):
        logger.warning(
            "Payment intent rejected: booking=%s method=%s profile=%s reason=profile_not_allowed",
            booking_id,
            method_id,
            payment_profile["profile"],
        )
        raise HTTPException(status_code=422, detail="Payment method is not available for this customer")

    if booking.get("payment_status") == "paid":
        raise HTTPException(status_code=409, detail="This booking is already paid")

    total_amount = await _authoritative_booking_amount(booking)
    if total_amount <= 0:
        raise HTTPException(status_code=422, detail="Booking amount is not ready")

    # Persist the server-authoritative amount/profile snapshot without changing
    # any of the existing booking lifecycle fields.
    await __import__("app.core.database", fromlist=["get_collection"]).get_collection("bookings").update_one(
        {"_id": booking_oid},
        {
            "$set": {
                "pricing.final_amount": total_amount,
                "pricing.payable_amount": total_amount,
                "payment_profile": payment_profile["profile"],
                "payment_profile_source": payment_profile["source"],
                "payment_country": payment_profile["country"],
                "whatsapp_country_code": payment_profile["whatsapp_country_code"],
            }
        },
    )
    booking["pricing"] = {
        **(booking.get("pricing") or {}),
        "final_amount": total_amount,
        "payable_amount": total_amount,
    }

    existing = await _find_reusable_payment(booking_oid, method_id)
    if existing:
        return _existing_response(existing, method_config)

    try:
        result = await create_booking_checkout(
            module=str(booking.get("service_type") or "booking"),
            booking_id=booking_oid,
            booking_code=str(booking.get("booking_code") or ""),
            customer=booking.get("customer") or {},
            gross_amount=total_amount,
            item_details=_payment_item_details(booking, total_amount),
            booking_collection="bookings",
            payment_mode="full_payment",
            metadata={
                "selected_payment_method": method_id,
                "payment_profile": payment_profile["profile"],
                "payment_profile_source": payment_profile["source"],
            },
            method_id=method_id,
        )
    except ValueError as exc:
        logger.warning(
            "Payment intent validation failed: booking=%s method=%s gateway=%s detail=%s",
            booking_id,
            method_id,
            method_config.get("gateway"),
            exc,
        )
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        logger.exception(
            "Payment intent gateway failed: booking=%s method=%s gateway=%s detail=%s",
            booking_id,
            method_id,
            method_config.get("gateway"),
            exc,
        )
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    data = build_checkout_response(result)
    data["reused"] = False
    data["payment"] = _serialize_payment(data.get("payment"))
    return _json_safe(data)


@router.post("/api/bookings/{booking_id}/payment-" + "intent", tags=["Payments"])
async def booking_payment_intent(booking_id: str, request: Request):
    return JSONResponse(await _create_payload(booking_id, request))


@router.post("/api/bookings/{booking_id}/checkout", tags=["Payments"])
async def booking_checkout(booking_id: str, request: Request):
    return JSONResponse(await _create_payload(booking_id, request))
