from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.core.database import get_collection
from app.routes.airport_transfer_booking_routes import templates

router = APIRouter()


@router.get("/{slug}", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_destination(request: Request, slug: str):
    destination = await get_collection("airport_transfer_destinations").find_one(
        {"slug": slug, "status": "published"}
    )
    if not destination:
        return HTMLResponse("Destination not found", status_code=404)

    seo = destination.get("seo") or {}
    title = seo.get("title") or f"Bali Airport Transfer to {destination.get('name') or slug} | Bro Dewata"
    description = seo.get("meta_description") or seo.get("intro") or "Private Bali airport transfer from Ngurah Rai International Airport."

    return templates.TemplateResponse(
        "public/airport_transfer_destination.html",
        {
            "request": request,
            "destination": destination,
            "title": title,
            "description": description,
        },
    )
