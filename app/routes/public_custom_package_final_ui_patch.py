from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import admin_packages
from app.routes.public_custom_package_auto_add_patch import custom_package_builder_static_shell_with_auto_add

router = admin_packages.router
_UI_FIX_SCRIPT = '<script src="/static/js/custom_package_location_ui_fix.js?v=20260617d" defer></script>'
_DIRECT_PLACES_SCRIPT = '<script src="/static/js/custom_package_google_places_direct.js?v=20260617a"></script>'
_GOOGLE_PLACES_SCRIPT = (
    '<script src="https://maps.googleapis.com/maps/api/js?key='
    + (settings.GOOGLE_MAPS_API_KEY or '')
    + '&libraries=places&callback=initCustomPackagePlacesAutocomplete" async defer></script>'
)
_GOOGLE_KEY_SCRIPT = f"<script>window.BD_GOOGLE_MAPS_API_KEY = {json.dumps(settings.GOOGLE_MAPS_API_KEY or '')};</script>"


def _normalize_custom_package_location_state(html: str) -> str:
    html = html.replace(
        "pickup:{name:'Seminyak Area',coordinates:[115.1686,-8.6913]}",
        "pickup:{name:'Away Bali Legian Camakila',coordinates:[115.1677,-8.7012]},same_as_pickup:true,dropoff:{name:'Same as pickup',coordinates:[115.1677,-8.7012]}",
    )
    html = html.replace(
        '<input id="pickup-name" class="field" value="Seminyak Area" placeholder="Hotel name or area"><input id="pickup-lng" type="hidden" value="115.1686"><input id="pickup-lat" type="hidden" value="-8.6913">',
        '<input id="pickup-name" class="field" value="Away Bali Legian Camakila" placeholder="Hotel name or area"><input id="pickup-lng" type="hidden" value="115.1677"><input id="pickup-lat" type="hidden" value="-8.7012">',
    )
    html = html.replace(
        '<label><span class="label">Drop-off Location</span><input id="dropoff-name" class="field" value="Same as pickup" disabled></label>',
        '<label><div class="bd-dropoff-label-row"><span class="label">Drop-off Location</span><label class="same-as-pickup-option"><input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span></label></div><input id="dropoff-name" class="field" value="Same as pickup" disabled><input id="dropoff-lng" type="hidden" value="115.1677"><input id="dropoff-lat" type="hidden" value="-8.7012"></label>',
    )
    return html


def _inject_final_ui_fix(html: str) -> str:
    html = _normalize_custom_package_location_state(html)
    if "custom_package_location_ui_fix.js" not in html:
        html = html.replace("</body>", f"{_UI_FIX_SCRIPT}\n</body>")
    if "BD_GOOGLE_MAPS_API_KEY" not in html:
        html = html.replace("</body>", f"{_GOOGLE_KEY_SCRIPT}\n</body>")
    if "custom_package_google_places_direct.js" not in html:
        html = html.replace("</body>", f"{_DIRECT_PLACES_SCRIPT}\n</body>")
    if "initCustomPackagePlacesAutocomplete" not in html:
        html = html.replace("</body>", f"{_GOOGLE_PLACES_SCRIPT}\n</body>")
    return html


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_with_final_location_ui(request: Request):
    response = await custom_package_builder_static_shell_with_auto_add(request)
    body = getattr(response, "body", b"")
    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    return HTMLResponse(content=_inject_final_ui_fix(html), status_code=response.status_code)


# Put this final UI route before earlier /packages/custom shell routes.
if router.routes:
    shell_route = router.routes.pop()
    router.routes.insert(0, shell_route)
