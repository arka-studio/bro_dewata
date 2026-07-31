from __future__ import annotations

import html
import re
from datetime import datetime

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.core.config import settings
from app.routes import admin_products, airport_transfer_booking_routes
from app.services.airport_transfer_search import AirportTransferSearchService
from app.services.passenger_luggage_validation import (
    PassengerLuggageValidationError,
    validate_passenger_luggage,
)
from app.services.airport_transfer_structured_data_service import (
    build_airport_transfer_structured_data,
)

router = admin_products.router
templates = airport_transfer_booking_routes.templates

AIRPORT_TRANSFER_TITLE = "Airport Transfer in Bali | Bro Dewata"
AIRPORT_TRANSFER_DESCRIPTION = (
    "Book a private Bali airport transfer with clear route details, vehicle tiers, "
    "and secure booking flow."
)
AIRPORT_TRANSFER_FALLBACK_HERO = "/static/uploads/units/tier-luxury-e39e56.webp"

_AIRPORT_TRANSFER_HERO_RE = re.compile(
    r"<img\b(?=[^>]*\balt=[\"']Premium airport pickup in Bali[\"'])"
    r"[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>",
    flags=re.IGNORECASE,
)

STOP_CATEGORIES = {
    "restaurant",
    "coffee_shop",
    "convenience_store",
    "pharmacy",
    "atm",
    "mini_market",
}


def _parse_stop_ids(value: str | list[str] | None) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        values = value
    else:
        values = str(value).split(",")
    return [str(item).strip() for item in values if str(item).strip()]


def _today_iso() -> str:
    return datetime.now().date().isoformat()


def _airport_transfer_hero_from_html(page_html: str) -> str:
    match = _AIRPORT_TRANSFER_HERO_RE.search(page_html)
    if not match:
        return AIRPORT_TRANSFER_FALLBACK_HERO
    return html.unescape(match.group(1)).strip() or AIRPORT_TRANSFER_FALLBACK_HERO


def _inject_airport_transfer_json_ld(response):
    marker = 'id="airport-transfer-json-ld"'
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    if marker in page_html or "</head>" not in page_html:
        return response

    json_ld = build_airport_transfer_structured_data(
        title=AIRPORT_TRANSFER_TITLE,
        description=AIRPORT_TRANSFER_DESCRIPTION,
        hero_image=_airport_transfer_hero_from_html(page_html),
    )
    script = (
        '<script id="airport-transfer-json-ld" type="application/ld+json">'
        f"{json_ld}</script>\n"
    )
    updated = page_html.replace("</head>", f"{script}</head>", 1)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


@router.get("/transportation/airport-transfer", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_page(request: Request):
    response = templates.TemplateResponse(
        "public/airport_transfer.html",
        {
            "request": request,
            "title": AIRPORT_TRANSFER_TITLE,
            "description": AIRPORT_TRANSFER_DESCRIPTION,
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        },
    )
    return _inject_airport_transfer_json_ld(response)


@router.get("/transportation/airport-transfer/stops", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_stops(
    request: Request,
    pickup_place_id: str = Query(""),
    pickup_name: str = Query(""),
    destination_place_id: str = Query(""),
    destination_name: str = Query(""),
    date: str = Query(""),
    time: str = Query(""),
    adults: int = Query(2),
    luggage: int = Query(2),
    selected_stop_place_ids: str = Query(""),
    category: str = Query("restaurant"),
    transfer_type: str = Query("Arrival"),
):
    category = category if category in STOP_CATEGORIES else "restaurant"
    selected_stop_ids = _parse_stop_ids(selected_stop_place_ids)

    if not pickup_place_id or not destination_place_id:
        return templates.TemplateResponse(
            "partials/transportation/_stop_cards.html",
            {
                "request": request,
                "category": category,
                "places": [],
                "selected_stop_ids": selected_stop_ids,
                "search_failed": False,
                "error_message": "Route details are missing. Please search again.",
            },
            status_code=200,
        )

    try:
        result = await AirportTransferSearchService.perform_search(
            transfer_type=transfer_type or "Arrival",
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            date=date or _today_iso(),
            time=time or "09:00",
            adults=adults or 2,
            luggage=luggage or 2,
            selected_stop_place_ids=selected_stop_ids,
        )
        optional_stops = result.get("optional_stops") or {}
        places = optional_stops.get(category) or []
        search_failed = bool((result.get("search_failures") or {}).get(category))
    except Exception:
        return templates.TemplateResponse(
            "partials/transportation/_stop_cards.html",
            {
                "request": request,
                "category": category,
                "places": [],
                "selected_stop_ids": selected_stop_ids,
                "search_failed": True,
                "error_message": f"Failed to load {category.replace('_', ' ')} stops.",
            },
            status_code=200,
        )

    return templates.TemplateResponse(
        "partials/transportation/_stop_cards.html",
        {
            "request": request,
            "category": category,
            "places": places,
            "selected_stop_ids": selected_stop_ids,
            "search_failed": search_failed,
            "error_message": None,
        },
    )


@router.post("/api/airport-transfer/search", tags=["Transportation"])
async def airport_transfer_search(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid search payload") from exc

    required = [
        "transfer_type",
        "pickup_place_id",
        "pickup_name",
        "destination_place_id",
        "destination_name",
        "date",
        "time",
    ]
    for key in required:
        if not payload.get(key):
            raise HTTPException(status_code=422, detail=f"{key} is required")

    try:
        adults, luggage = validate_passenger_luggage(
            payload.get("adults", 1),
            payload.get("luggage", 0),
        )
    except PassengerLuggageValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        result = await AirportTransferSearchService.perform_search(
            transfer_type=str(payload.get("transfer_type") or "Arrival"),
            pickup_place_id=str(payload["pickup_place_id"]),
            pickup_name=str(payload["pickup_name"]),
            destination_place_id=str(payload["destination_place_id"]),
            destination_name=str(payload["destination_name"]),
            date=str(payload["date"]),
            time=str(payload["time"]),
            adults=adults,
            luggage=luggage,
            selected_stop_place_ids=payload.get("selected_stop_place_ids") or [],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Airport transfer search failed") from exc

    result["service_type"] = "airport_transfer"
    return JSONResponse(result)
