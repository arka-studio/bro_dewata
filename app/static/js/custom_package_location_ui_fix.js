(() => {
  const PICKUP_NAME = 'Away Bali Legian Camakila';
  const PICKUP_PLACE_ID = 'ChIJYXU3hd1G0i0RVsl1kZnCGqgJl';
  const FALLBACK_COORDS = [115.1677, -8.7012];

  const q = (id) => document.getElementById(id);
  const getState = () => {
    try { return typeof state !== 'undefined' ? state : null; } catch (_) { return null; }
  };
  const validCoords = (coords) => Array.isArray(coords) && coords.length >= 2 && Number.isFinite(Number(coords[0])) && Number.isFinite(Number(coords[1]));
  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[ch]));
  const formatMoney = (value) => {
    const number = Number(value || 0);
    if (!number) return 'On request';
    return 'IDR ' + new Intl.NumberFormat('id-ID').format(number);
  };

  function ensureStyle(){
    if (q('bd-location-ui-fix-style')) return;
    const style = document.createElement('style');
    style.id = 'bd-location-ui-fix-style';
    style.textContent = '.bd-dropoff-label-row{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:8px}.bd-dropoff-label-row .label{margin-bottom:0}.same-as-pickup-option{display:inline-flex;align-items:center;gap:6px;margin:0;color:#3d4a3d;font-size:12px;font-weight:800;white-space:nowrap}.same-as-pickup-option input{width:15px;height:15px;accent-color:#006e2e}.same-as-pickup-option span{letter-spacing:.02em}@media(max-width:420px){.bd-dropoff-label-row{align-items:flex-start}.same-as-pickup-option{font-size:11px}}';
    document.head.appendChild(style);
  }

  function ensureInlineDropoffCheckbox(){
    const dropInput = q('dropoff-name');
    if (!dropInput) return;
    const wrapper = dropInput.closest('label');
    if (!wrapper || wrapper.querySelector('.bd-dropoff-label-row')) return;

    let title = wrapper.querySelector(':scope > .label') || wrapper.querySelector('.label');
    if (!title) {
      title = document.createElement('span');
      title.className = 'label';
      title.textContent = 'Drop-off Location';
    }

    let option = q('same-as-pickup')?.closest('.same-as-pickup-option');
    if (!option) {
      option = document.createElement('label');
      option.className = 'same-as-pickup-option';
      option.innerHTML = '<input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span>';
    }

    const row = document.createElement('div');
    row.className = 'bd-dropoff-label-row';
    row.appendChild(title);
    row.appendChild(option);
    wrapper.insertBefore(row, dropInput);

    if (!q('dropoff-lng')) {
      const lng = document.createElement('input');
      lng.id = 'dropoff-lng';
      lng.type = 'hidden';
      lng.value = String(FALLBACK_COORDS[0]);
      dropInput.insertAdjacentElement('afterend', lng);
    }
    if (!q('dropoff-lat')) {
      const lat = document.createElement('input');
      lat.id = 'dropoff-lat';
      lat.type = 'hidden';
      lat.value = String(FALLBACK_COORDS[1]);
      dropInput.insertAdjacentElement('afterend', lat);
    }
  }

  function setPickup(coords = FALLBACK_COORDS){
    const pickupInput = q('pickup-name');
    const pickupLng = q('pickup-lng');
    const pickupLat = q('pickup-lat');
    const safeCoords = validCoords(coords) ? [Number(coords[0]), Number(coords[1])] : FALLBACK_COORDS;
    if (pickupInput) pickupInput.value = PICKUP_NAME;
    if (pickupLng) pickupLng.value = String(safeCoords[0]);
    if (pickupLat) pickupLat.value = String(safeCoords[1]);
    const builderState = getState();
    if (builderState) builderState.pickup = { name: PICKUP_NAME, coordinates: safeCoords };
    if (q('same-as-pickup')?.checked !== false) setDropoffSameAsPickup();
  }

  function setDropoffSameAsPickup(){
    const builderState = getState();
    const pickupCoords = builderState?.pickup?.coordinates || FALLBACK_COORDS;
    const dropInput = q('dropoff-name');
    const dropLng = q('dropoff-lng');
    const dropLat = q('dropoff-lat');
    const same = q('same-as-pickup');
    if (same) same.checked = true;
    if (dropInput) {
      dropInput.value = 'Same as pickup';
      dropInput.disabled = true;
    }
    if (dropLng) dropLng.value = String(pickupCoords[0]);
    if (dropLat) dropLat.value = String(pickupCoords[1]);
    if (builderState) {
      builderState.same_as_pickup = true;
      builderState.dropoff = { name: 'Same as pickup', coordinates: pickupCoords };
    }
  }

  function enableDropoff(){
    const builderState = getState();
    const dropInput = q('dropoff-name');
    if (dropInput) {
      dropInput.disabled = false;
      if (dropInput.value === 'Same as pickup') dropInput.value = '';
      dropInput.focus();
    }
    if (builderState) {
      builderState.same_as_pickup = false;
      builderState.dropoff = builderState.dropoff || { name: '', coordinates: builderState.pickup?.coordinates || FALLBACK_COORDS };
    }
  }

  function patchRenderRoute(){
    window.renderRoute = function(){
      const builderState = getState();
      const list = q('route-list');
      if (!builderState || !list) return;
      list.innerHTML = '';

      const start = document.createElement('div');
      start.className = 'route-item';
      start.innerHTML = '<div class="node">S</div><div class="route-content"><div class="route-title">Pickup: ' + escapeHtml(builderState.pickup?.name || PICKUP_NAME) + '</div><div class="route-sub">Start ' + escapeHtml(builderState.start_time || '09:00') + '</div></div>';
      list.appendChild(start);

      (builderState.selected || []).forEach((destination, index) => {
        const ticket = destination.ticket_required ? ' • Ticket ' + formatMoney(destination.adult_ticket_price) + '/adult' : '';
        const item = document.createElement('div');
        item.className = 'route-item';
        item.innerHTML = '<div class="node">' + (index + 1) + '</div><div class="route-content"><div class="route-title">' + escapeHtml(destination.name) + '</div><div class="route-sub">' + escapeHtml(destination.region || '') + ' • Est. ' + (Math.round(Number(destination.estimated_stop_minutes || 90) / 60 * 10) / 10) + 'h visit' + ticket + '</div></div><button class="remove-btn" data-slug="' + escapeHtml(destination.slug) + '"><span class="material-symbols-outlined">close</span></button>';
        list.appendChild(item);
      });

      const customDropoff = builderState.same_as_pickup === false;
      const endName = customDropoff ? (builderState.dropoff?.name || 'Drop-off location') : 'Same as pickup';
      const endSub = customDropoff ? 'Private route ends at selected drop-off' : 'Private route ends at pickup area';
      const end = document.createElement('div');
      end.className = 'route-item';
      end.innerHTML = '<div class="node">E</div><div class="route-content"><div class="route-title">Drop-off: ' + escapeHtml(endName) + '</div><div class="route-sub">' + endSub + '</div></div>';
      list.appendChild(end);

      const count = q('selected-count');
      const stops = q('summary-stops');
      if (count) count.textContent = (builderState.selected || []).length + ' stops selected';
      if (stops) stops.textContent = (builderState.selected || []).length + ' stops';
    };
  }

  function patchRoutePreviewPayload(){
    if (window.__bdLocationUiFetchPatched) return;
    window.__bdLocationUiFetchPatched = true;
    const originalFetch = window.fetch.bind(window);
    window.fetch = function(input, init){
      const url = typeof input === 'string' ? input : input?.url || '';
      if (url.includes('/api/packages/custom/route-preview') && init?.body) {
        try {
          const builderState = getState();
          const body = JSON.parse(init.body);
          const same = builderState?.same_as_pickup !== false;
          body.pickup_location = builderState?.pickup || { name: PICKUP_NAME, coordinates: FALLBACK_COORDS };
          body.same_as_pickup = same;
          body.dropoff_location = same ? null : builderState?.dropoff || null;
          init = { ...init, body: JSON.stringify(body) };
        } catch (_) {}
      }
      return originalFetch(input, init);
    };
  }

  function repaint(){
    if (typeof window.renderRoute === 'function') window.renderRoute();
    if (typeof window.renderSummary === 'function') window.renderSummary();
    if (typeof window.previewRoute === 'function') window.previewRoute();
  }

  function resolvePickupByPlaceId(){
    if (!window.google?.maps?.places) return;
    const service = new google.maps.places.PlacesService(document.createElement('div'));
    service.getDetails({ placeId: PICKUP_PLACE_ID, fields: ['name', 'formatted_address', 'geometry'] }, (place, status) => {
      if (status !== google.maps.places.PlacesServiceStatus.OK || !place?.geometry?.location) return;
      setPickup([place.geometry.location.lng(), place.geometry.location.lat()]);
      repaint();
    });
  }

  function init(){
    ensureStyle();
    ensureInlineDropoffCheckbox();
    patchRenderRoute();
    patchRoutePreviewPayload();
    setPickup(FALLBACK_COORDS);
    setDropoffSameAsPickup();
    q('same-as-pickup')?.addEventListener('change', (event) => {
      if (event.target.checked) setDropoffSameAsPickup();
      else enableDropoff();
      repaint();
    });
    repaint();
    if (window.google?.maps?.places) resolvePickupByPlaceId();
    else {
      const timer = window.setInterval(() => {
        if (!window.google?.maps?.places) return;
        window.clearInterval(timer);
        resolvePickupByPlaceId();
      }, 250);
      window.setTimeout(() => window.clearInterval(timer), 8000);
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
})();
