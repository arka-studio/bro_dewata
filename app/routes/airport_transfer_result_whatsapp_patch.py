"""Patch airport transfer result WhatsApp support link to use settings.

The result page has client-side JavaScript that previously opened a hardcoded
placeholder WhatsApp number. This patch mounts an earlier route for the same
path and swaps the generated link to the configured business number.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import admin_products, airport_transfer_booking_routes

router = admin_products.router
templates = airport_transfer_booking_routes.templates


def _whatsapp_number() -> str:
    return settings.BRO_DEWATA_WHATSAPP_NUMBER.strip().replace("+", "").replace(" ", "")


@router.get("/transportation/airport-transfer/result", response_class=HTMLResponse, tags=["Pages"])
async def airport_transfer_result_with_env_whatsapp(request: Request):
    context = {
        "request": request,
        "title": "Your Airport Transfer Options - Bro Dewata",
        "description": "Select from standard, premium, or luxury private airport transfers in Bali with customizable detours.",
        "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        "whatsapp_number": _whatsapp_number(),
    }

    html = templates.env.get_template("public/airport_transfer_result.html").render(context)
    html = html.replace(
        "https://wa.me/628123456789?text=${text}",
        "https://wa.me/" + _whatsapp_number() + "?text=${text}",
    )
    return HTMLResponse(content=html)
