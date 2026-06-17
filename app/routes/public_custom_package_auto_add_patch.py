from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.public_custom_package_destination_shimmer_patch import custom_package_builder_static_shell
from app.routes.public_custom_package_routes import _property_card

router = admin_packages.router

_AUTO_ADD_SCRIPT = """
<script id="custom-package-auto-add-destination">
(function(){
  function destinationPayloadForRoute(dest){
    return {
      slug: dest.slug,
      name: dest.name || '',
      region: dest.region || '',
      coordinates: Array.isArray(dest.coordinates) ? dest.coordinates : null,
      estimated_stop_minutes: Number(dest.estimated_stop_minutes || 90),
      adult_ticket_price: Number(dest.adult_ticket_price || 0),
      child_ticket_price: Number(dest.child_ticket_price || 0),
      ticket_currency: dest.ticket_currency || 'IDR',
      ticket_required: Boolean(dest.ticket_required)
    };
  }

  function syncDestinationCardButton(slug){
    if(!slug || typeof CSS === 'undefined' || !CSS.escape) return;
    const btn = document.querySelector('.dest-card[data-slug="' + CSS.escape(slug) + '"] .add-btn');
    if(btn){
      btn.classList.add('active');
      btn.textContent = 'Remove';
    }
  }

  async function autoAddDestinationFromUrl(){
    const params = new URLSearchParams(window.location.search);
    const slug = (params.get('destination') || '').trim();
    if(!slug) return;

    try{
      if(typeof state === 'undefined' || !Array.isArray(state.selected)) return;
      if(state.selected.some(function(destination){ return destination.slug === slug; })){
        syncDestinationCardButton(slug);
        return;
      }

      const response = await fetch('/api/packages/custom/destination/' + encodeURIComponent(slug), {
        headers: {'Accept':'application/json','X-Requested-With':'fetch'}
      });
      if(!response.ok) throw new Error('Destination exact request failed: ' + response.status);
      const payload = await response.json();
      const destination = payload.destination;
      if(!destination || !destination.slug) return;

      state.selected.push(destinationPayloadForRoute(destination));
      syncDestinationCardButton(destination.slug);

      if(typeof previewRoute === 'function'){
        await previewRoute();
      }else{
        if(typeof renderRoute === 'function') renderRoute();
        if(typeof renderSummary === 'function') renderSummary();
      }
    }catch(error){
      console.warn('Could not auto-add destination from URL', error);
    }
  }

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', function(){ window.setTimeout(autoAddDestinationFromUrl, 700); }, {once:true});
  }else{
    window.setTimeout(autoAddDestinationFromUrl, 700);
  }
})();
</script>
"""
_LOCATION_SCRIPT = (
    f"<script>window.BD_GOOGLE_MAPS_API_KEY = {json.dumps(settings.GOOGLE_MAPS_API_KEY or '')};</script>"
    '<script src="/static/js/custom_package_location_autocomplete.js" defer></script>'
    '<script src="/static/js/custom_package_location_ui_fix.js" defer></script>'
)
_SESSION_SCRIPT = '<script src="/static/js/custom_package_route_session.js" defer></script>'


def _normalize_location_fields(html: str) -> str:
    html = html.replace(
        '<input id="pickup-name" class="field" value="Seminyak Area" placeholder="Hotel name or area"><input id="pickup-lng" type="hidden" value="115.1686"><input id="pickup-lat" type="hidden" value="-8.6913">',
        '<input id="pickup-name" class="field" value="Away Bali Legian Camakila" placeholder="Hotel name or area"><input id="pickup-lng" type="hidden" value="115.1677"><input id="pickup-lat" type="hidden" value="-8.7012">',
    )
    html = html.replace(
        '<label><span class="label">Drop-off Location</span><input id="dropoff-name" class="field" value="Same as pickup" disabled></label>',
        '<label><div class="bd-dropoff-label-row"><span class="label">Drop-off Location</span><label class="same-as-pickup-option"><input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span></label></div><input id="dropoff-name" class="field" value="Same as pickup" disabled><input id="dropoff-lng" type="hidden" value="115.1677"><input id="dropoff-lat" type="hidden" value="-8.7012"></label>',
    )
    html = html.replace(
        '<span class="label">Drop-off Location</span><input id="dropoff-name" class="field" value="Same as pickup" disabled>',
        '<div class="bd-dropoff-label-row"><span class="label">Drop-off Location</span><label class="same-as-pickup-option"><input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span></label></div><input id="dropoff-name" class="field" value="Same as pickup" disabled><input id="dropoff-lng" type="hidden" value="115.1677"><input id="dropoff-lat" type="hidden" value="-8.7012">',
    )
    return html


def _inject_auto_add_script(html: str) -> str:
    html = _normalize_location_fields(html)
    if "custom-package-auto-add-destination" not in html:
        html = html.replace("</body>", f"{_AUTO_ADD_SCRIPT}\n</body>")
    if "custom_package_location_autocomplete.js" not in html:
        html = html.replace("</body>", f"{_LOCATION_SCRIPT}\n</body>")
    if "custom_package_route_session.js" not in html:
        html = html.replace("</body>", f"{_SESSION_SCRIPT}\n</body>")
    return html


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_static_shell_with_auto_add(request: Request):
    response = await custom_package_builder_static_shell(request)
    body = getattr(response, "body", b"")
    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    return HTMLResponse(content=_inject_auto_add_script(html), status_code=response.status_code)


@router.get("/api/packages/custom/destination/{slug}", response_class=JSONResponse, tags=["Public Custom Package"])
async def custom_package_destination_by_slug(slug: str):
    doc = await get_collection("properties").find_one({
        "slug": slug,
        "is_published": {"$ne": False},
    })
    if not doc:
        return JSONResponse({"detail": "Destination not found."}, status_code=404)

    destination = await _property_card(doc)
    if not destination.get("slug") or not destination.get("coordinates"):
        return JSONResponse({"detail": "Destination is not available for custom package routing."}, status_code=404)

    return JSONResponse({"destination": destination})


# Place this shell override before the previous /packages/custom override.
if router.routes:
    exact_destination_route = router.routes.pop()
    shell_route = router.routes.pop()
    router.routes.insert(0, shell_route)
    router.routes.insert(1, exact_destination_route)
