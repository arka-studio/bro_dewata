from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.public_custom_package_routes import (
    _property_card,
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
    properties = await get_collection("properties").find({"is_published": {"$ne": False}}).sort("updated_at", -1).to_list(length=200)
    destination_cards = []
    for doc in properties:
        card = await _property_card(doc)
        if card.get("slug") and card.get("coordinates"):
            destination_cards.append(card)

    tiers = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).to_list(length=80)
    tiers.sort(key=_tier_sort_key)
    tier_cards = [_tier_card(tier) for tier in tiers]

    categories = []
    seen = set()
    for card in destination_cards:
        key = card.get("category_key") or "destination"
        if key not in seen:
            categories.append({"key": key, "label": card.get("category")})
            seen.add(key)
        if len(categories) >= 8:
            break

    template_response = templates.TemplateResponse(
        "public/custom_package_builder.html",
        {
            "request": request,
            "title": "Custom Bali Package Builder | Bro Dewata",
            "description": "Build a custom Bali itinerary with your own destinations, private transport, and route estimate.",
            "destinations": destination_cards[:120],
            "categories": categories,
            "tiers": tier_cards,
            "mapbox_access_token": settings.MAPBOX_ACCESS_TOKEN,
            "whatsapp_number": _whatsapp_number(),
        },
    )

    body = template_response.body.decode("utf-8")
    patch = '<script src="/static/js/custom_package_realtime_map_fix.js?v=2"></script>'
    if patch not in body:
        body = body.replace("</body>", f"  {patch}\n</body>")

    # Important: do not copy TemplateResponse headers here.
    # The original Content-Length belongs to the pre-injected body and causes
    # RuntimeError: Response content longer than Content-Length.
    return HTMLResponse(content=body, status_code=template_response.status_code)
