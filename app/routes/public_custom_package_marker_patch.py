from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages
from app.routes.public_custom_package_auto_add_patch import custom_package_builder_static_shell_with_auto_add

router = admin_packages.router

_LABELED_MARKER_PATCH = r"""
<script id="bd-custom-package-labeled-marker-patch">
(function(){
  function patchLabeledMarkers(){
    if(window.__BD_CUSTOM_PACKAGE_LABELED_MARKERS__) return;
    if(typeof ensureMap !== 'function' || typeof state === 'undefined' || typeof mapboxgl === 'undefined') return;
    window.__BD_CUSTOM_PACKAGE_LABELED_MARKERS__ = true;

    function validCoords(point){
      return Array.isArray(point) && point.length >= 2 && Number.isFinite(Number(point[0])) && Number.isFinite(Number(point[1]));
    }
    function sameCoords(a, b){
      return validCoords(a) && validCoords(b) && Math.abs(Number(a[0]) - Number(b[0])) < 0.000001 && Math.abs(Number(a[1]) - Number(b[1])) < 0.000001;
    }
    function normalPoint(point){
      return validCoords(point) ? [Number(point[0]), Number(point[1])] : null;
    }
    function currentOrderedSelected(){
      if(typeof orderedSelected === 'function') return orderedSelected();
      return Array.isArray(state.selected) ? state.selected : [];
    }
    function markerElement(label, kind){
      const el = document.createElement('div');
      el.textContent = label;
      el.style.width = kind === 'endpoint' ? '30px' : '28px';
      el.style.height = kind === 'endpoint' ? '30px' : '28px';
      el.style.borderRadius = '999px';
      el.style.display = 'grid';
      el.style.placeItems = 'center';
      el.style.background = kind === 'dropoff' ? '#f59e0b' : (kind === 'endpoint' ? '#006e2e' : '#00b14f');
      el.style.color = '#fff';
      el.style.fontWeight = '800';
      el.style.fontSize = '12px';
      el.style.border = '2px solid #fff';
      el.style.boxShadow = '0 8px 20px rgba(0,0,0,.25)';
      el.style.zIndex = kind === 'dropoff' ? '7' : '6';
      return el;
    }
    function markerOffsetFor(point, seen){
      if(!validCoords(point)) return [0, 0];
      const key = Number(point[0]).toFixed(3) + ',' + Number(point[1]).toFixed(3);
      const count = seen.get(key) || 0;
      seen.set(key, count + 1);
      if(count === 0) return [0, 0];
      const offsets = [[18,0],[-18,0],[0,18],[0,-18],[14,14],[-14,-14],[14,-14],[-14,14]];
      return offsets[(count - 1) % offsets.length];
    }
    function routeMarkerItems(){
      const pickup = normalPoint(state.pickup && state.pickup.coordinates);
      const items = [];
      if(pickup){
        items.push({label:'S', kind:'endpoint', point:pickup, name:(state.pickup && state.pickup.name) || 'Pickup'});
      }
      currentOrderedSelected().forEach(function(destination, index){
        const point = normalPoint(destination.coordinates);
        if(point){
          items.push({label:String(index + 1), kind:'destination', point, name:destination.name || ('Stop ' + (index + 1))});
        }
      });
      let endpoint = null;
      let endpointName = 'Drop-off: Same as pickup';
      const customDropoff = state.same_as_pickup === false;
      if(customDropoff && state.dropoff && validCoords(state.dropoff.coordinates)){
        endpoint = normalPoint(state.dropoff.coordinates);
        endpointName = state.dropoff.name || 'Drop-off';
      }else if(pickup){
        endpoint = pickup;
      }
      if(endpoint){
        items.push({label:'E', kind:customDropoff ? 'dropoff' : 'endpoint', point:endpoint, name:endpointName});
      }
      return items;
    }

    window.drawMap = function drawMapWithLabeledMarkers(geometry){
      const m = ensureMap();
      if(!m) return;
      try{
        markers.forEach(marker => marker.remove());
        markers = [];
      }catch(_error){
        window.markers = [];
      }

      const items = routeMarkerItems();
      const points = items.map(item => item.point).filter(validCoords);
      const seen = new Map();

      items.forEach(function(item){
        if(!validCoords(item.point)) return;
        const offset = markerOffsetFor(item.point, seen);
        const marker = new mapboxgl.Marker({element: markerElement(item.label, item.kind), offset})
          .setLngLat(item.point)
          .setPopup(new mapboxgl.Popup({offset:24}).setText(item.name || item.label))
          .addTo(m);
        markers.push(marker);
      });

      function update(){
        try{
          if(m.getLayer('route-line')) m.removeLayer('route-line');
          if(m.getSource('route')) m.removeSource('route');
        }catch(_error){}

        if(geometry && geometry.coordinates && geometry.coordinates.length){
          m.addSource('route', {type:'geojson', data:{type:'Feature', geometry}});
          m.addLayer({id:'route-line', type:'line', source:'route', paint:{'line-color':'#00b14f','line-width':5,'line-opacity':.9}});
        }

        if(points.length){
          const bounds = new mapboxgl.LngLatBounds();
          points.forEach(point => bounds.extend(point));
          if(points.length === 1 || points.every(point => sameCoords(point, points[0]))){
            m.setCenter(points[0]);
          }else{
            m.fitBounds(bounds, {padding:70, maxZoom:12});
          }
        }
      }

      if(m.loaded()) update();
      else m.once('load', update);
    };
  }

  function runPatch(){
    patchLabeledMarkers();
    window.setTimeout(patchLabeledMarkers, 0);
    window.setTimeout(patchLabeledMarkers, 300);
  }

  runPatch();
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', runPatch, {once:true});
  else window.setTimeout(runPatch, 0);
  window.addEventListener('pageshow', runPatch);
})();
</script>
"""


def _inject_labeled_marker_patch(html: str) -> str:
    html = html.replace("custom_package_google_places_direct.js?v=20260621-refactor", "custom_package_google_places_direct.js?v=20260621-labeled-markers")
    if "bd-custom-package-labeled-marker-patch" not in html:
        html = html.replace("</body>", f"{_LABELED_MARKER_PATCH}\n</body>")
    return html


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_labeled_marker_patch(request: Request):
    response = await custom_package_builder_static_shell_with_auto_add(request)
    body = getattr(response, "body", b"")
    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    return HTMLResponse(content=_inject_labeled_marker_patch(html), status_code=response.status_code)


# Ensure this focused patch route wins over the earlier custom package shell route.
if router.routes:
    marker_route = router.routes.pop()
    router.routes.insert(0, marker_route)
