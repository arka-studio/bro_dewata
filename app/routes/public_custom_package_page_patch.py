from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.public_custom_package_routes import (
    CUSTOM_DESTINATION_PAGE_SIZE,
    _destination_categories,
    _destination_page,
    _tier_card,
    _tier_sort_key,
    _whatsapp_number,
    templates,
)

router = admin_packages.router


def _remove_existing(path: str, method: str) -> None:
    router.routes[:] = [
        route
        for route in router.routes
        if not (getattr(route, "path", None) == path and method in (getattr(route, "methods", set()) or set()))
    ]


_remove_existing("/packages/custom", "GET")


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_page_realtime_patch(request: Request):
    first_destination_page = await _destination_page(page=1, per_page=CUSTOM_DESTINATION_PAGE_SIZE)

    tiers = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).to_list(length=80)
    tiers.sort(key=_tier_sort_key)
    tier_cards = [_tier_card(tier) for tier in tiers]
    categories = await _destination_categories()

    template_response = templates.TemplateResponse(
        "public/custom_package_builder.html",
        {
            "request": request,
            "title": "Custom Bali Package Builder | Bro Dewata",
            "description": "Build a custom Bali itinerary with your own destinations, private transport, and route estimate.",
            "destinations": first_destination_page["destinations"],
            "destination_pagination": first_destination_page["pagination"],
            "categories": categories,
            "tiers": tier_cards,
            "mapbox_access_token": settings.MAPBOX_ACCESS_TOKEN,
            "whatsapp_number": _whatsapp_number(),
        },
    )

    body = template_response.body.decode("utf-8")
    patch = '<script src="/static/js/custom_package_realtime_map_fix.js?v=3"></script>'
    if patch not in body:
        body = body.replace("</body>", f"  {patch}\n</body>")

    return HTMLResponse(content=body, status_code=template_response.status_code)
