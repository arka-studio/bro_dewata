from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import admin_packages
from app.routes.public_custom_package_auto_add_patch import custom_package_builder_static_shell_with_auto_add

router = admin_packages.router
_DIRECT_PLACES_SCRIPT = '<script src="/static/js/custom_package_google_places_direct.js?v=20260620-places-autocomplete" defer></script>'
_GOOGLE_PLACES_SCRIPT = (
    '<script src="https://maps.googleapis.com/maps/api/js?key='
    + (settings.GOOGLE_MAPS_API_KEY or '')
    + '&libraries=places&callback=initCustomPackagePlacesAutocomplete" async defer></script>'
)
_GOOGLE_KEY_SCRIPT = f"<script>window.BD_GOOGLE_MAPS_API_KEY = {json.dumps(settings.GOOGLE_MAPS_API_KEY or '')};</script>"
_DROPOFF_INLINE_STYLE = """
<style id="bd-dropoff-inline-style">
  .bd-dropoff-field{min-width:0}
  .bd-dropoff-label-row{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;min-width:0;white-space:nowrap}
  .bd-dropoff-label-row .label{display:inline-flex;align-items:center;margin-bottom:0;min-width:0}
  .same-as-pickup-option{display:inline-flex;align-items:center;gap:6px;margin:0;color:#3d4a3d;font-size:12px;font-weight:800;line-height:1;white-space:nowrap;flex:0 0 auto}
  .same-as-pickup-option input{width:15px;height:15px;margin:0;accent-color:#006e2e;flex:0 0 auto}
  @media(max-width:640px){.bd-dropoff-label-row{gap:6px}.same-as-pickup-option{font-size:11px}.bd-dropoff-label-row .label{font-size:10px;letter-spacing:.07em}}
  @media(max-width:380px){.same-as-pickup-option{font-size:10px;gap:4px}.same-as-pickup-option input{width:13px;height:13px}.bd-dropoff-label-row .label{font-size:9px;letter-spacing:.05em}}
</style>
"""


def _normalize_custom_package_location_state(html: str) -> str:
    html = html.replace(
        "pickup:{name:'Seminyak Area',coordinates:[115.1686,-8.6913]}",
        "pickup:{name:'Away Bali Legian Camakila',coordinates:[115.1677,-8.7012]},same_as_pickup:true,dropoff:{name:'Same as pickup',coordinates:[115.1677,-8.7012]}",
    )
    html = html.replace(
        '<input id="pickup-name" class="field" value="Seminyak Area" placeholder="Hotel name or area"><input id="pickup-lng" type="hidden" value="115.1686"><input id="pickup-lat" type="hidden" value="-8.6913">',
        '<input id="pickup-name" class="field" value="Away Bali Legian Camakila" placeholder="Hotel name or area"><input id="pickup-lng" type="hidden" value="115.1677"><input id="pickup-lat" type="hidden" value="-8.7012"><input id="pickup-place-id" type="hidden" value="ChIJYXU3hd1G0i0RVsl1kZnCGqgJl">',
    )
    html = html.replace(
        '<label><span class="label">Drop-off Location</span><input id="dropoff-name" class="field" value="Same as pickup" disabled></label>',
        '<div class="bd-dropoff-field"><div class="bd-dropoff-label-row"><span class="label">Drop-off Location</span><label class="same-as-pickup-option" for="same-as-pickup"><input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span></label></div><input id="dropoff-name" class="field" value="Same as pickup" disabled><input id="dropoff-lng" type="hidden" value="115.1677"><input id="dropoff-lat" type="hidden" value="-8.7012"><input id="dropoff-place-id" type="hidden" value="ChIJYXU3hd1G0i0RVsl1kZnCGqgJl"></div>',
    )
    return html


def _inject_final_ui_fix(html: str) -> str:
    html = _normalize_custom_package_location_state(html)
    if "bd-dropoff-inline-style" not in html:
        html = html.replace("</head>", f"{_DROPOFF_INLINE_STYLE}\n</head>")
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
