from __future__ import annotations

import html
import re

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.routes import admin_products
from app.services.private_drop_off_search import PrivateDropOffSearchService
from app.services.passenger_luggage_validation import (
    PassengerLuggageValidationError,
    validate_passenger_luggage,
)
from app.services.private_drop_off_structured_data_service import (
    build_private_drop_off_structured_data,
)

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

PRIVATE_DROP_OFF_TITLE = "Private Drop Off Across Bali | Bro Dewata"
PRIVATE_DROP_OFF_DESCRIPTION = (
    "Book private point to point transport across Bali with flexible pickup and "
    "local driver support."
)
PRIVATE_DROP_OFF_FALLBACK_HERO = "/static/uploads/units/tier-premium-a5db3e.webp"

_PRIVATE_DROP_OFF_HERO_RE = re.compile(
    r"<img\b(?=[^>]*\balt=[\"']Private drop off service in Bali[\"'])"
    r"[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>",
    flags=re.IGNORECASE,
)


def _private_drop_off_hero_from_html(page_html: str) -> str:
    match = _PRIVATE_DROP_OFF_HERO_RE.search(page_html)
    if not match:
        return PRIVATE_DROP_OFF_FALLBACK_HERO
    return html.unescape(match.group(1)).strip() or PRIVATE_DROP_OFF_FALLBACK_HERO


def _inject_private_drop_off_json_ld(response):
    marker = 'id="private-drop-off-json-ld"'
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    if marker in page_html or "</head>" not in page_html:
        return response

    json_ld = build_private_drop_off_structured_data(
        title=PRIVATE_DROP_OFF_TITLE,
        description=PRIVATE_DROP_OFF_DESCRIPTION,
        hero_image=_private_drop_off_hero_from_html(page_html),
    )
    script = (
        '<script id="private-drop-off-json-ld" type="application/ld+json">'
        f"{json_ld}</script>\n"
    )
    updated = page_html.replace("</head>", f"{script}</head>", 1)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


@router.get("/transportation/private-drop-off", response_class=HTMLResponse, tags=["Transportation"])
async def dropoff_page(request: Request):
    response = templates.TemplateResponse(
        "public/private_drop_off.html",
        {
            "request": request,
            "title": PRIVATE_DROP_OFF_TITLE,
            "description": PRIVATE_DROP_OFF_DESCRIPTION,
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        },
    )
    return _inject_private_drop_off_json_ld(response)


@router.get("/transportation/private-drop-off/result", response_class=HTMLResponse, tags=["Transportation"])
async def dropoff_result_page(request: Request):
    return templates.TemplateResponse(
        "public/private_drop_off_result.html",
        {
            "request": request,
            "title": "Private Drop Off Options | Bro Dewata",
            "description": "Review your private drop off route, vehicle options, and estimated price.",
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        },
    )


@router.post("/api/private-drop-off/search", tags=["Transportation"])
async def private_dropoff_search(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid search payload") from exc

    required = ["pickup_place_id", "pickup_name", "destination_place_id", "destination_name", "date", "time"]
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

    result = await PrivateDropOffSearchService.perform_search(
        pickup_place_id=payload["pickup_place_id"],
        pickup_name=payload["pickup_name"],
        destination_place_id=payload["destination_place_id"],
        destination_name=payload["destination_name"],
        date=payload["date"],
        time=payload["time"],
        adults=adults,
        luggage=luggage,
    )
    return JSONResponse(result)
