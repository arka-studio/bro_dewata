from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages
from app.routes.public_custom_package_one_day_print_patch import custom_package_builder_one_day_print_patch

router = admin_packages.router

_ROUTE_LEGS_UI_CSS = r"""
<style id="bd-custom-package-route-legs-css">
  .route-legs-panel{border:1px solid var(--border);border-radius:16px;background:#f8f9fa;padding:13px 14px;margin:12px 0;font-size:13px;line-height:1.45;color:#3d4a3d}.route-legs-panel strong{display:block;color:var(--text);font-size:14px;margin-bottom:8px}.route-leg-list{display:grid;gap:7px}.route-leg-item{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:start;border-top:1px solid rgba(0,0,0,.06);padding-top:7px}.route-leg-item:first-child{border-top:0;padding-top:0}.route-leg-path{min-width:0;color:#1f2937;font-weight:700}.route-leg-path small{display:block;color:#6b7280;font-weight:600;margin-top:2px}.route-leg-meta{white-space:nowrap;color:var(--green-dark);font-weight:800}.route-legs-empty{color:#6b7280;margin:0}.print-route-legs{margin-top:18px;border:1px solid #d1d5db;border-radius:14px;padding:14px}.print-route-legs h2{font-size:16px;margin:0 0 8px}.print-route-legs table{width:100%;border-collapse:collapse}.print-route-legs th,.print-route-legs td{border-bottom:1px solid #e5e7eb;padding:8px;text-align:left;vertical-align:top}.print-route-legs th{font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:#6b7280}
</style>
"""

_ROUTE_LEGS_UI_SCRIPT = r"""
<script id="bd-custom-package-route-legs-script">
(function(){
  const PANEL_ID = 'custom-route-legs-panel';
  const PRINT_BLOCK_ID = 'print-route-legs-block';

  function getState(){try{return typeof state !== 'undefined' ? state : null;}catch(_){return null;}}
  function esc(value){return String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));}
  function minutesLabel(minutes){
    const n = Number(minutes || 0);
    if(!Number.isFinite(n) || n <= 0) return '-';
    const h = Math.floor(n / 60);
    const m = Math.round(n % 60);
    if(h <= 0) return m + ' min';
    return m ? `${h}h ${m}m` : `${h}h`;
  }
  function kmLabel(km){
    const n = Number(km || 0);
    if(!Number.isFinite(n) || n <= 0) return '-';
    return `${n.toFixed(n >= 10 ? 0 : 1)} km`;
  }
  function routeLegs(){
    const preview = getState()?.preview || {};
    return Array.isArray(preview.route_legs) ? preview.route_legs : [];
  }
  function ensurePanel(){
    let panel = document.getElementById(PANEL_ID);
    if(panel) return panel;
    panel = document.createElement('div');
    panel.id = PANEL_ID;
    panel.className = 'route-legs-panel';
    const gate = document.getElementById('one-day-itinerary-gate');
    const warnings = document.getElementById('warnings');
    const submit = document.getElementById('submit-request');
    if(gate) gate.insertAdjacentElement('afterend', panel);
    else if(warnings && warnings.parentElement) warnings.insertAdjacentElement('afterend', panel);
    else if(submit) submit.insertAdjacentElement('beforebegin', panel);
    else return null;
    return panel;
  }
  function renderRouteLegs(){
    const panel = ensurePanel();
    if(!panel) return;
    const s = getState();
    const preview = s?.preview;
    const legs = routeLegs();
    if(!preview){
      panel.innerHTML = '<strong>Driving Legs</strong><p class="route-legs-empty">Leg timing will appear after the route estimate is calculated.</p>';
      return;
    }
    if(!legs.length){
      panel.innerHTML = '<strong>Driving Legs</strong><p class="route-legs-empty">Per-leg timing is unavailable. The total driving estimate is still shown in the summary.</p>';
      return;
    }
    panel.innerHTML = `<strong>Driving Legs</strong><div class="route-leg-list">${legs.map((leg, index) => `
      <div class="route-leg-item">
        <div class="route-leg-path">${index + 1}. ${esc(leg.from)} → ${esc(leg.to)}<small>${kmLabel(leg.distance_km)}</small></div>
        <div class="route-leg-meta">${minutesLabel(leg.duration_minutes)}</div>
      </div>
    `).join('')}</div>`;
  }
  function appendPrintRouteLegs(){
    const legs = routeLegs();
    const printPanel = document.getElementById('print-itinerary-content');
    const doc = printPanel?.querySelector('.print-doc');
    if(!doc) return;
    doc.querySelector(`#${PRINT_BLOCK_ID}`)?.remove();
    if(!legs.length) return;
    const block = document.createElement('div');
    block.id = PRINT_BLOCK_ID;
    block.className = 'print-route-legs';
    block.innerHTML = `<h2>Driving Legs</h2><table><thead><tr><th>#</th><th>Route</th><th>Distance</th><th>Drive</th></tr></thead><tbody>${legs.map((leg, index) => `
      <tr><td>${index + 1}</td><td>${esc(leg.from)} → ${esc(leg.to)}</td><td>${kmLabel(leg.distance_km)}</td><td>${minutesLabel(leg.duration_minutes)}</td></tr>
    `).join('')}</tbody></table>`;
    const note = doc.querySelector('.print-note');
    if(note) note.insertAdjacentElement('beforebegin', block);
    else doc.appendChild(block);
  }
  function patchRenderSummary(){
    if(window.__BD_ROUTE_LEGS_RENDER_PATCHED__) return;
    if(typeof window.renderSummary !== 'function') return;
    const original = window.renderSummary;
    window.renderSummary = function(){
      const result = original.apply(this, arguments);
      window.setTimeout(renderRouteLegs, 0);
      return result;
    };
    window.__BD_ROUTE_LEGS_RENDER_PATCHED__ = true;
  }
  function bindPrint(){
    const button = document.getElementById('print-itinerary');
    if(!button || button.dataset.bdRouteLegsPrintBound) return;
    button.dataset.bdRouteLegsPrintBound = '1';
    button.addEventListener('click', function(){window.setTimeout(appendPrintRouteLegs, 5);});
  }
  function boot(){
    patchRenderSummary();
    bindPrint();
    renderRouteLegs();
    let attempts = 0;
    const timer = window.setInterval(function(){
      attempts += 1;
      patchRenderSummary();
      bindPrint();
      renderRouteLegs();
      if(attempts > 60 || (window.__BD_ROUTE_LEGS_RENDER_PATCHED__ && document.getElementById(PANEL_ID))) window.clearInterval(timer);
    }, 250);
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, {once:true}); else boot();
})();
</script>
"""


def _inject_route_legs_ui(html: str) -> str:
    if "bd-custom-package-route-legs-css" not in html:
        html = html.replace("</head>", f"{_ROUTE_LEGS_UI_CSS}\n</head>")
    if "bd-custom-package-route-legs-script" not in html:
        html = html.replace("</body>", f"{_ROUTE_LEGS_UI_SCRIPT}\n</body>")
    return html


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_route_legs_ui_patch(request: Request):
    response = await custom_package_builder_one_day_print_patch(request)
    body = getattr(response, "body", b"")
    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    return HTMLResponse(content=_inject_route_legs_ui(html), status_code=response.status_code)


# Keep this patch route first so it wins over the earlier custom package overrides.
if router.routes:
    route_legs_route = router.routes.pop()
    router.routes.insert(0, route_legs_route)
