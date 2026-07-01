"""Patch airport transfer result page runtime links.

The result page template still contains some legacy inline JavaScript. This route
renders the existing template, replaces the hardcoded WhatsApp number, and injects
the Continue Booking override so users move to the real checkout/payment flow.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import admin_products, airport_transfer_booking_routes

router = admin_products.router
templates = airport_transfer_booking_routes.templates


CONTINUE_BOOKING_SCRIPT = '<script src="/static/js/airport_transfer_continue_patch.js?v=20260701-continue-booking"></script>'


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
    if CONTINUE_BOOKING_SCRIPT not in html:
        html = html.replace("</body>", CONTINUE_BOOKING_SCRIPT + "\n</body>")
    return HTMLResponse(content=html)
