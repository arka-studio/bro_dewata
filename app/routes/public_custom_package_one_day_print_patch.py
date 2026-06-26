from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages
from app.routes.public_custom_package_marker_patch import custom_package_builder_labeled_marker_patch

router = admin_packages.router

_ONE_DAY_PRINT_CSS = r"""
<style id="bd-one-day-itinerary-print-css">
  .one-day-gate{border-radius:16px;padding:13px 14px;margin:14px 0;border:1px solid var(--border);font-size:13px;line-height:1.5;color:#3d4a3d;background:#f8f9fa}
  .one-day-gate strong{display:block;color:var(--text);font-size:14px;margin-bottom:3px}.one-day-gate p{margin:0}.one-day-gate.ok{background:var(--green-soft);border-color:rgba(0,110,46,.18);color:#174e2a}.one-day-gate.ok strong{color:var(--green-dark)}.one-day-gate.block{background:#fff1f2;border-color:#fecdd3;color:#7f1d1d}.one-day-gate.block strong{color:#991b1b}.one-day-gate.neutral{background:#f3f4f5;border-color:var(--border);color:#3d4a3d}.one-day-gate-meta{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}.one-day-pill{display:inline-flex;align-items:center;border-radius:999px;background:#fff;border:1px solid rgba(0,0,0,.08);padding:4px 8px;font-size:11px;font-weight:800;color:inherit}.summary-actions{display:grid;gap:10px;margin-top:10px}.btn-print{width:100%;background:#fff;border:1px solid var(--border);color:var(--text)}.btn-print:disabled{opacity:.5;cursor:not-allowed}#print-itinerary-content{display:none}
  @media print{
    @page{margin:16mm}body{background:#fff!important;color:#111!important}.header,.page,.footer,.sticky-bottom{display:none!important}#print-itinerary-content{display:block!important;font-family:Inter,Arial,sans-serif;color:#111;padding:0}.print-doc{max-width:780px;margin:0 auto}.print-brand{font-weight:800;color:#006e2e;font-size:13px;letter-spacing:.12em;text-transform:uppercase}.print-title{margin:8px 0 4px;font-size:28px;letter-spacing:-.03em}.print-sub{margin:0 0 20px;color:#4b5563}.print-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:18px 0}.print-box{border:1px solid #d1d5db;border-radius:12px;padding:12px}.print-label{display:block;font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:#6b7280;font-weight:800;margin-bottom:5px}.print-value{font-weight:700;line-height:1.4}.print-table{width:100%;border-collapse:collapse;margin-top:14px}.print-table th,.print-table td{border-bottom:1px solid #e5e7eb;padding:10px 8px;text-align:left;vertical-align:top}.print-table th{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:#6b7280}.print-total{margin-top:18px;border:1px solid #d1d5db;border-radius:14px;padding:14px;background:#f9fafb}.print-note{margin-top:18px;color:#4b5563;font-size:12px;line-height:1.6}.print-warning{margin-top:8px;color:#7f1d1d;font-size:12px}
  }
</style>
"""

_ONE_DAY_PRINT_SCRIPT = r"""
<script id="bd-one-day-itinerary-print-script">
(function(){
  const GATE_ID = 'one-day-itinerary-gate';
  const PRINT_BUTTON_ID = 'print-itinerary';
  const PRINT_PANEL_ID = 'print-itinerary-content';

  function getState(){
    try{return typeof state !== 'undefined' ? state : null;}catch(_){return null;}
  }
  function esc(value){
    return String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  }
  function money(value){
    const n = Number(value || 0);
    return n > 0 ? 'IDR ' + Math.round(n).toLocaleString('en-US') : 'On request';
  }
  function minutesLabel(minutes){
    const n = Number(minutes || 0);
    if(!Number.isFinite(n) || n <= 0) return '-';
    const hours = Math.floor(n / 60);
    const mins = Math.round(n % 60);
    if(hours <= 0) return mins + ' min';
    return mins ? (hours + 'h ' + mins + 'm') : (hours + 'h');
  }
  function selectedDestinations(){
    const s = getState();
    try{if(typeof orderedSelected === 'function') return orderedSelected();}catch(_){}
    return Array.isArray(s && s.selected) ? s.selected : [];
  }
  function readCurrentState(){
    try{if(typeof readState === 'function') readState();}catch(_){}
    return getState();
  }
  function dailyLimitText(preview){
    const minutes = Number(preview && preview.daily_limit_minutes || 0);
    return minutes > 0 ? minutesLabel(minutes) : '1 day';
  }
  function previewHoursText(preview){
    const minutes = Number(preview && preview.total_estimated_minutes || 0);
    return minutes > 0 ? minutesLabel(minutes) : '-';
  }
  function oneDayStatus(){
    const s = readCurrentState();
    const destinations = selectedDestinations();
    const preview = s && s.preview;
    if(!destinations.length){
      return {ok:false, canRequest:false, canPrint:false, level:'neutral', title:'Build a 1-day itinerary first', message:'Add at least one destination before requesting or printing this itinerary.', meta:[]};
    }
    if(!preview){
      return {ok:false, canRequest:false, canPrint:false, level:'neutral', title:'Calculating route estimate', message:'Route preview is still being calculated. Please wait for the summary to update.', meta:[]};
    }
    const recommendedDays = Number(preview.recommended_days || 1);
    if(preview.is_valid === false){
      return {ok:false, canRequest:false, canPrint:false, level:'block', title:'This route needs adjustment', message:'One or more route points are invalid or outside the supported Bali route area. Please adjust destinations or locations first.', meta:[`${destinations.length} stop${destinations.length > 1 ? 's' : ''}`, previewHoursText(preview)]};
    }
    if(recommendedDays > 1){
      return {ok:false, canRequest:false, canPrint:false, level:'block', title:'Itinerary is too long for 1 day', message:`Estimated duration is ${previewHoursText(preview)}, while this 1-day builder limit is ${dailyLimitText(preview)}. Remove some destinations or create the next day as a separate itinerary.`, meta:[`${recommendedDays} days suggested`, `${destinations.length} stops`]};
    }
    return {ok:true, canRequest:true, canPrint:true, level:'ok', title:'Valid 1-day itinerary', message:'This itinerary fits into one day. You can print it or submit the request to Bro Dewata.', meta:[`${destinations.length} stop${destinations.length > 1 ? 's' : ''}`, previewHoursText(preview)]};
  }
  function ensureControls(){
    const submit = document.getElementById('submit-request');
    if(!submit) return {};

    let gate = document.getElementById(GATE_ID);
    if(!gate){
      gate = document.createElement('div');
      gate.id = GATE_ID;
      gate.className = 'one-day-gate neutral';
      const warnings = document.getElementById('warnings');
      if(warnings && warnings.parentElement) warnings.insertAdjacentElement('afterend', gate);
      else submit.insertAdjacentElement('beforebegin', gate);
    }

    let printButton = document.getElementById(PRINT_BUTTON_ID);
    if(!printButton){
      printButton = document.createElement('button');
      printButton.id = PRINT_BUTTON_ID;
      printButton.type = 'button';
      printButton.className = 'btn btn-print';
      printButton.textContent = 'Print Itinerary';
      submit.insertAdjacentElement('beforebegin', printButton);
    }

    let panel = document.getElementById(PRINT_PANEL_ID);
    if(!panel){
      panel = document.createElement('div');
      panel.id = PRINT_PANEL_ID;
      document.body.appendChild(panel);
    }
    return {submit, gate, printButton, panel};
  }
  function buildPrintContent(){
    const {panel} = ensureControls();
    if(!panel) return;
    const s = readCurrentState() || {};
    const preview = s.preview || {};
    const destinations = selectedDestinations();
    const activeTier = document.querySelector('.tier-card.active h3')?.textContent || s.vehicle_tier || '-';
    const pickupName = s.pickup?.name || document.getElementById('pickup-name')?.value || '-';
    const dropoffName = s.same_as_pickup === false ? (s.dropoff?.name || document.getElementById('dropoff-name')?.value || '-') : 'Same as pickup';
    const adults = Number(s.adults || document.getElementById('adults')?.textContent || 0);
    const children = Number(s.children || document.getElementById('children')?.textContent || 0);
    const group = `${adults || 0} Adult${adults === 1 ? '' : 's'}${children ? ', ' + children + ' Children' : ''}`;
    const pricing = preview.pricing || {};
    const rows = destinations.map((destination, index) => `
      <tr>
        <td>${index + 1}</td>
        <td><strong>${esc(destination.name || destination.slug || 'Destination')}</strong><br><span>${esc(destination.region || '')}</span></td>
        <td>${minutesLabel(destination.estimated_stop_minutes || 90)}</td>
        <td>${destination.ticket_required ? esc(money(destination.adult_ticket_price)) + ' / adult' : 'On request'}</td>
      </tr>
    `).join('');
    const warnings = Array.isArray(preview.warnings) ? preview.warnings : [];
    panel.innerHTML = `
      <div class="print-doc">
        <div class="print-brand">Bro Dewata</div>
        <h1 class="print-title">Custom Bali 1-Day Itinerary</h1>
        <p class="print-sub">Generated from Bro Dewata custom package builder. Final availability and pricing are confirmed by the Bro Dewata team.</p>
        <div class="print-grid">
          <div class="print-box"><span class="print-label">Date & Time</span><div class="print-value">${esc(s.date || '-')} ${esc(s.start_time || '')}</div></div>
          <div class="print-box"><span class="print-label">Guests</span><div class="print-value">${esc(group)}</div></div>
          <div class="print-box"><span class="print-label">Pickup</span><div class="print-value">${esc(pickupName)}</div></div>
          <div class="print-box"><span class="print-label">Drop-off</span><div class="print-value">${esc(dropoffName)}</div></div>
          <div class="print-box"><span class="print-label">Vehicle</span><div class="print-value">${esc(activeTier)}</div></div>
          <div class="print-box"><span class="print-label">Estimated Total</span><div class="print-value">${esc(pricing.grand_total_text || document.getElementById('summary-total')?.textContent || 'On request')}</div></div>
        </div>
        <table class="print-table">
          <thead><tr><th>#</th><th>Destination</th><th>Visit</th><th>Ticket</th></tr></thead>
          <tbody>${rows || '<tr><td colspan="4">No destinations selected.</td></tr>'}</tbody>
        </table>
        <div class="print-total">
          <strong>Route Estimate</strong><br>
          Driving: ${esc(minutesLabel(preview.driving_duration_minutes))} · Visit: ${esc(minutesLabel(preview.stop_duration_minutes))} · Buffer: ${esc(minutesLabel(preview.buffer_minutes))}<br>
          Total Duration: ${esc(minutesLabel(preview.total_estimated_minutes))}<br>
          Transport: ${esc(pricing.transport_total_text || 'On request')} · Tickets: ${esc(pricing.ticket_total_text || 'On request')}
        </div>
        ${warnings.length ? '<div class="print-warning">' + warnings.map(esc).join('<br>') + '</div>' : ''}
        <p class="print-note">Note: This printout is an itinerary estimate, not a confirmed booking voucher. Please confirm final route, timing, ticket prices, and vehicle availability with Bro Dewata.</p>
      </div>
    `;
  }
  function updateOneDayGate(){
    const controls = ensureControls();
    if(!controls.submit) return;
    const status = oneDayStatus();
    controls.gate.className = `one-day-gate ${status.level}`;
    controls.gate.innerHTML = `<strong>${esc(status.title)}</strong><p>${esc(status.message)}</p>${status.meta && status.meta.length ? '<div class="one-day-gate-meta">' + status.meta.map(item => `<span class="one-day-pill">${esc(item)}</span>`).join('') + '</div>' : ''}`;
    controls.submit.disabled = !status.canRequest;
    controls.submit.setAttribute('aria-disabled', String(!status.canRequest));
    controls.submit.title = status.canRequest ? '' : status.title;
    controls.printButton.disabled = !status.canPrint;
    controls.printButton.title = status.canPrint ? 'Print this 1-day itinerary' : status.title;
    buildPrintContent();
  }
  function patchRenderSummary(){
    if(window.__BD_ONE_DAY_RENDER_SUMMARY_PATCHED__) return;
    if(typeof window.renderSummary !== 'function') return;
    const original = window.renderSummary;
    window.renderSummary = function(){
      const result = original.apply(this, arguments);
      window.setTimeout(updateOneDayGate, 0);
      return result;
    };
    window.__BD_ONE_DAY_RENDER_SUMMARY_PATCHED__ = true;
  }
  function bindEvents(){
    const controls = ensureControls();
    if(controls.printButton && !controls.printButton.dataset.bdOneDayBound){
      controls.printButton.dataset.bdOneDayBound = '1';
      controls.printButton.addEventListener('click', function(event){
        const status = oneDayStatus();
        if(!status.canPrint){event.preventDefault(); updateOneDayGate(); controls.gate?.scrollIntoView({behavior:'smooth', block:'center'}); return;}
        buildPrintContent();
        window.setTimeout(function(){window.print();}, 50);
      });
    }
    if(controls.submit && !controls.submit.dataset.bdOneDayGuardBound){
      controls.submit.dataset.bdOneDayGuardBound = '1';
      controls.submit.addEventListener('click', function(event){
        const status = oneDayStatus();
        if(!status.canRequest){
          event.preventDefault();
          event.stopImmediatePropagation();
          updateOneDayGate();
          controls.gate?.scrollIntoView({behavior:'smooth', block:'center'});
        }
      }, true);
    }
    ['trip-date','start-time','pickup-name','dropoff-name','same-as-pickup'].forEach(id => {
      const el = document.getElementById(id);
      if(el && !el.dataset.bdOneDayChangeBound){
        el.dataset.bdOneDayChangeBound = '1';
        el.addEventListener('change', () => window.setTimeout(updateOneDayGate, 50));
        el.addEventListener('input', () => window.setTimeout(updateOneDayGate, 150));
      }
    });
  }
  function boot(){
    patchRenderSummary();
    bindEvents();
    updateOneDayGate();
    let attempts = 0;
    const timer = window.setInterval(function(){
      attempts += 1;
      patchRenderSummary();
      bindEvents();
      updateOneDayGate();
      if(attempts > 40 || window.__BD_ONE_DAY_RENDER_SUMMARY_PATCHED__) window.clearInterval(timer);
    }, 250);
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, {once:true}); else boot();
})();
</script>
"""


def _inject_one_day_print_guard(html: str) -> str:
    if "bd-one-day-itinerary-print-css" not in html:
        html = html.replace("</head>", f"{_ONE_DAY_PRINT_CSS}\n</head>")
    if "bd-one-day-itinerary-print-script" not in html:
        html = html.replace("</body>", f"{_ONE_DAY_PRINT_SCRIPT}\n</body>")
    return html


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_one_day_print_patch(request: Request):
    response = await custom_package_builder_labeled_marker_patch(request)
    body = getattr(response, "body", b"")
    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    return HTMLResponse(content=_inject_one_day_print_guard(html), status_code=response.status_code)


# Keep this patch route first so it wins over the earlier custom package overrides.
if router.routes:
    one_day_route = router.routes.pop()
    router.routes.insert(0, one_day_route)
