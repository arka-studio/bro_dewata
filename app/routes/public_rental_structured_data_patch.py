from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import rental_routes
from app.services.rental_structured_data_service import build_rental_structured_data

router = rental_routes.router
_original_rental_page = rental_routes.rental_page

_RENTAL_TITLE = "Car Rental in Bali | Bro Dewata"
_RENTAL_DESCRIPTION = (
    "Browse Bro Dewata rental units in Bali, compare vehicle features, and check "
    "availability via WhatsApp."
)
_RENTAL_FALLBACK_HERO = "/static/uploads/units/tier-standart-b04bf6.webp"


def _inject_rental_json_ld(
    response,
    *,
    rental_units: list[dict] | None = None,
    featured_unit: dict | None = None,
):
    marker = 'id="rental-json-ld"'
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    if marker in page_html or "</head>" not in page_html:
        return response

    context = getattr(response, "context", None) or {}
    units = rental_units if rental_units is not None else list(context.get("rental_units") or [])
    featured = featured_unit if featured_unit is not None else context.get("featured_unit")
    hero_image = (
        (featured or {}).get("cover_url")
        or next((unit.get("cover_url") for unit in units if unit.get("cover_url")), None)
        or _RENTAL_FALLBACK_HERO
    )

    json_ld = build_rental_structured_data(
        units,
        title=_RENTAL_TITLE,
        description=_RENTAL_DESCRIPTION,
        hero_image=hero_image,
    )
    script = f'<script id="rental-json-ld" type="application/ld+json">{json_ld}</script>\n'
    updated = page_html.replace("</head>", f"{script}</head>", 1)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


@router.get("/transportation/rental", response_class=HTMLResponse, tags=["Transportation"])
async def rental_structured_data_patch(request: Request):
    response = await _original_rental_page(request)
    return _inject_rental_json_ld(response)


def _promote_route() -> None:
    wrapper_index = None
    original_index = None
    for index, route in enumerate(router.routes):
        endpoint_name = getattr(getattr(route, "endpoint", None), "__name__", "")
        if endpoint_name == "rental_structured_data_patch":
            wrapper_index = index
        elif endpoint_name == "rental_page":
            original_index = index

    if wrapper_index is None or original_index is None:
        return
    wrapper = router.routes.pop(wrapper_index)
    if wrapper_index < original_index:
        original_index -= 1
    router.routes.insert(original_index, wrapper)


_promote_route()
