from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import admin_products, airport_transfer_booking_routes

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
