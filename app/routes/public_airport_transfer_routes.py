from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.core.config import settings
from app.routes import admin_products, airport_transfer_booking_routes
from app.services.airport_transfer_search import AirportTransferSearchService

router = admin_products.router
templates = airport_transfer_booking_routes.templates


@router.get("/transportation/airport-transfer", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_page(request: Request):
    return templates.TemplateResponse(
        "public/airport_transfer.html",
        {
            "request": request,
            "title": "Airport Transfer in Bali | Bro Dewata",
            "description": "Book a private Bali airport transfer with clear route details, vehicle tiers, and secure booking flow.",
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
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
        result = await AirportTransferSearchService.perform_search(
            transfer_type=str(payload.get("transfer_type") or "Arrival"),
            pickup_place_id=str(payload["pickup_place_id"]),
            pickup_name=str(payload["pickup_name"]),
            destination_place_id=str(payload["destination_place_id"]),
            destination_name=str(payload["destination_name"]),
            date=str(payload["date"]),
            time=str(payload["time"]),
            adults=int(payload.get("adults") or 1),
            luggage=int(payload.get("luggage") or 0),
            selected_stop_place_ids=payload.get("selected_stop_place_ids") or [],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Airport transfer search failed") from exc

    result["service_type"] = "airport_transfer"
    return JSONResponse(result)
