(() => {
  const DEFAULT_PICKUP_NAME = 'Away Padma';
  const DEFAULT_PICKUP_COORDS = [115.1677, -8.7012];
  const GOOGLE_MAPS_URL = 'https://maps.googleapis.com/maps/api/js';

  const getBuilderState = () => {
    try {
      return typeof state !== 'undefined' ? state : null;
    } catch (_) {
      return null;
    }
  };

  const q = (id) => document.getElementById(id);
  const coordsValid = (coords) => Array.isArray(coords) && coords.length >= 2 && Number.isFinite(Number(coords[0])) && Number.isFinite(Number(coords[1]));
  const coordsFromInputs = () => [Number(q('pickup-lng')?.value || DEFAULT_PICKUP_COORDS[0]), Number(q('pickup-lat')?.value || DEFAULT_PICKUP_COORDS[1])];

  function ensureStyle(){
    if (document.getElementById('bd-location-autocomplete-style')) return;
    const style = document.createElement('style');
    style.id = 'bd-location-autocomplete-style';
    style.textContent = '.same-as-pickup-option{display:flex;align-items:center;gap:8px;margin:-2px 0 8px;color:#3d4a3d;font-size:12px;font-weight:800}.same-as-pickup-option input{width:16px;height:16px;accent-color:#006e2e}.same-as-pickup-option span{letter-spacing:.04em}';
    document.head.appendChild(style);
  }

  function ensureDropoffControls(){
    const dropInput = q('dropoff-name');
    if (!dropInput || q('same-as-pickup')) return;
    const label = dropInput.closest('label');
    const row = document.createElement('label');
    row.className = 'same-as-pickup-option';
    row.innerHTML = '<input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span>';
    label?.insertBefore(row, dropInput);

    if (!q('dropoff-lng')) {
      const lng = document.createElement('input');
      lng.type = 'hidden';
      lng.id = 'dropoff-lng';
      lng.value = String(DEFAULT_PICKUP_COORDS[0]);
      dropInput.insertAdjacentElement('afterend', lng);
    }
    if (!q('dropoff-lat')) {
      const lat = document.createElement('input');
      lat.type = 'hidden';
      lat.id = 'dropoff-lat';
      lat.value = String(DEFAULT_PICKUP_COORDS[1]);
      dropInput.insertAdjacentElement('afterend', lat);
    }
  }

  function setPickup(name, coords){
    const pickupInput = q('pickup-name');
    const lng = q('pickup-lng');
    const lat = q('pickup-lat');
    const builderState = getBuilderState();
    const safeCoords = coordsValid(coords) ? [Number(coords[0]), Number(coords[1])] : coordsFromInputs();
    if (pickupInput) pickupInput.value = name || pickupInput.value || DEFAULT_PICKUP_NAME;
    if (lng) lng.value = String(safeCoords[0]);
    if (lat) lat.value = String(safeCoords[1]);
    if (builderState) builderState.pickup = { name: pickupInput?.value || DEFAULT_PICKUP_NAME, coordinates: safeCoords };
    if (q('same-as-pickup')?.checked) setDropoffSameAsPickup();
  }

  function setDropoff(name, coords){
    const dropInput = q('dropoff-name');
    const dropLng = q('dropoff-lng');
    const dropLat = q('dropoff-lat');
    const builderState = getBuilderState();
    const safeCoords = coordsValid(coords) ? [Number(coords[0]), Number(coords[1])] : coordsFromInputs();
    if (dropInput) dropInput.value = name || dropInput.value || 'Same as pickup';
    if (dropLng) dropLng.value = String(safeCoords[0]);
    if (dropLat) dropLat.value = String(safeCoords[1]);
    if (builderState) builderState.dropoff = { name: dropInput?.value || 'Same as pickup', coordinates: safeCoords };
  }

  function setDropoffSameAsPickup(){
    const pickupInput = q('pickup-name');
    const dropInput = q('dropoff-name');
    const builderState = getBuilderState();
    const pickupCoords = builderState?.pickup?.coordinates || coordsFromInputs();
    if (dropInput) {
      dropInput.value = 'Same as pickup';
      dropInput.disabled = true;
    }
    setDropoff('Same as pickup', pickupCoords);
    if (builderState) {
      builderState.same_as_pickup = true;
      builderState.dropoff = { name: 'Same as pickup', coordinates: pickupCoords };
      if (pickupInput) builderState.pickup.name = pickupInput.value || DEFAULT_PICKUP_NAME;
    }
  }

  function setDropoffEditable(){
    const dropInput = q('dropoff-name');
    const builderState = getBuilderState();
    if (dropInput) {
      dropInput.disabled = false;
      if (dropInput.value === 'Same as pickup') dropInput.value = '';
      dropInput.focus();
    }
    if (builderState) {
      builderState.same_as_pickup = false;
      builderState.dropoff = builderState.dropoff || { name: '', coordinates: builderState.pickup?.coordinates || DEFAULT_PICKUP_COORDS };
    }
  }

  function repaint(){
    if (typeof previewRoute === 'function') previewRoute();
    else {
      if (typeof renderRoute === 'function') renderRoute();
      if (typeof renderSummary === 'function') renderSummary();
    }
  }

  function patchReadState(){
    const original = window.readState;
    window.readState = function(){
      if (typeof original === 'function') original();
      const builderState = getBuilderState();
      if (!builderState) return;
      const pickupInput = q('pickup-name');
      const dropInput = q('dropoff-name');
      const same = q('same-as-pickup')?.checked !== false;
      builderState.pickup = { name: pickupInput?.value || DEFAULT_PICKUP_NAME, coordinates: coordsFromInputs() };
      builderState.same_as_pickup = same;
      if (same) {
        builderState.dropoff = { name: 'Same as pickup', coordinates: builderState.pickup.coordinates };
      } else {
        builderState.dropoff = {
          name: dropInput?.value || 'Drop-off location',
          coordinates: [Number(q('dropoff-lng')?.value || builderState.pickup.coordinates[0]), Number(q('dropoff-lat')?.value || builderState.pickup.coordinates[1])]
        };
      }
    };
  }

  function patchRoutePreviewPayload(){
    if (window.__bdRoutePreviewPayloadPatched) return;
    window.__bdRoutePreviewPayloadPatched = true;
    const originalFetch = window.fetch.bind(window);
    window.fetch = function(input, init){
      const url = typeof input === 'string' ? input : input?.url || '';
      if (url.includes('/api/packages/custom/route-preview') && init?.body) {
        try {
          if (typeof window.readState === 'function') window.readState();
          const builderState = getBuilderState();
          const body = JSON.parse(init.body);
          const same = builderState?.same_as_pickup !== false;
          body.same_as_pickup = same;
          body.dropoff_location = same ? null : builderState?.dropoff || null;
          init = { ...init, body: JSON.stringify(body) };
        } catch (_) {}
      }
      return originalFetch(input, init);
    };
  }

  function patchRenderRoute(){
    window.renderRoute = function(){
      const builderState = getBuilderState();
      const list = q('route-list');
      if (!builderState || !list) return;
      list.innerHTML = '';
      const start = document.createElement('div');
      start.className = 'route-item';
      start.innerHTML = '<div class="node">S</div><div class="route-content"><div class="route-title">Pickup: ' + esc(builderState.pickup?.name || DEFAULT_PICKUP_NAME) + '</div><div class="route-sub">Start ' + esc(builderState.start_time || '09:00') + '</div></div>';
      list.appendChild(start);
      builderState.selected.forEach((d, i) => {
        const ticket = d.ticket_required ? ' • Ticket ' + money(d.adult_ticket_price) + '/adult' : '';
        const item = document.createElement('div');
        item.className = 'route-item';
        item.innerHTML = '<div class="node">' + (i + 1) + '</div><div class="route-content"><div class="route-title">' + esc(d.name) + '</div><div class="route-sub">' + esc(d.region) + ' • Est. ' + (Math.round(d.estimated_stop_minutes / 60 * 10) / 10) + 'h visit' + ticket + '</div></div><button class="remove-btn" data-slug="' + esc(d.slug) + '"><span class="material-symbols-outlined">close</span></button>';
        list.appendChild(item);
      });
      const endName = builderState.same_as_pickup === false ? (builderState.dropoff?.name || 'Drop-off location') : 'Same as pickup';
      const endSub = builderState.same_as_pickup === false ? 'Private route ends at selected drop-off' : 'Private route ends at pickup area';
      const end = document.createElement('div');
      end.className = 'route-item';
      end.innerHTML = '<div class="node">E</div><div class="route-content"><div class="route-title">Drop-off: ' + esc(endName) + '</div><div class="route-sub">' + endSub + '</div></div>';
      list.appendChild(end);
      const count = q('selected-count');
      const summaryStops = q('summary-stops');
      if (count) count.textContent = builderState.selected.length + ' stops selected';
      if (summaryStops) summaryStops.textContent = builderState.selected.length + ' stops';
    };
  }

  function initAutocompleteInput(input, onPlace){
    if (!window.google?.maps?.places || !input) return;
    const autocomplete = new google.maps.places.Autocomplete(input, {
      componentRestrictions: { country: 'id' },
      fields: ['place_id', 'name', 'formatted_address', 'geometry']
    });
    autocomplete.addListener('place_changed', () => {
      const place = autocomplete.getPlace();
      const loc = place?.geometry?.location;
      if (!loc) return;
      const name = place.name || place.formatted_address || input.value;
      onPlace(name, [loc.lng(), loc.lat()]);
      repaint();
    });
  }

  function resolveAwayPadma(){
    if (!window.google?.maps?.places) return;
    const pickupInput = q('pickup-name');
    if (!pickupInput || pickupInput.value !== DEFAULT_PICKUP_NAME) return;
    const service = new google.maps.places.PlacesService(document.createElement('div'));
    service.findPlaceFromQuery({ query: 'Away Padma Bali', fields: ['name', 'formatted_address', 'geometry'] }, (results, status) => {
      if (status !== google.maps.places.PlacesServiceStatus.OK || !results?.[0]?.geometry?.location) return;
      const place = results[0];
      setPickup(DEFAULT_PICKUP_NAME, [place.geometry.location.lng(), place.geometry.location.lat()]);
      repaint();
    });
  }

  window.BDLocationSyncFromState = function(){
    const builderState = getBuilderState();
    if (!builderState) return;
    const pickupInput = q('pickup-name');
    const dropInput = q('dropoff-name');
    if (pickupInput && builderState.pickup?.name) pickupInput.value = builderState.pickup.name;
    if (coordsValid(builderState.pickup?.coordinates)) {
      q('pickup-lng').value = String(builderState.pickup.coordinates[0]);
      q('pickup-lat').value = String(builderState.pickup.coordinates[1]);
    }
    const sameCheckbox = q('same-as-pickup');
    if (sameCheckbox) sameCheckbox.checked = builderState.same_as_pickup !== false;
    if (builderState.same_as_pickup === false) {
      if (dropInput) {
        dropInput.disabled = false;
        dropInput.value = builderState.dropoff?.name || '';
      }
      if (coordsValid(builderState.dropoff?.coordinates)) {
        q('dropoff-lng').value = String(builderState.dropoff.coordinates[0]);
        q('dropoff-lat').value = String(builderState.dropoff.coordinates[1]);
      }
    } else {
      setDropoffSameAsPickup();
    }
  };

  window.bdInitLocationAutocomplete = function(){
    initAutocompleteInput(q('pickup-name'), setPickup);
    initAutocompleteInput(q('dropoff-name'), setDropoff);
    resolveAwayPadma();
  };

  function loadGooglePlaces(){
    if (window.google?.maps?.places) return window.bdInitLocationAutocomplete();
    const key = window.BD_GOOGLE_MAPS_API_KEY || '';
    if (!key) return;
    if (document.querySelector('script[data-bd-google-places]')) return;
    const script = document.createElement('script');
    script.dataset.bdGooglePlaces = '1';
    script.src = GOOGLE_MAPS_URL + '?key=' + encodeURIComponent(key) + '&libraries=places&callback=bdInitLocationAutocomplete';
    script.async = true;
    script.defer = true;
    document.head.appendChild(script);
  }

  function boot(){
    ensureStyle();
    ensureDropoffControls();
    patchReadState();
    patchRoutePreviewPayload();
    patchRenderRoute();
    const builderState = getBuilderState();
    if (builderState) {
      const currentPickup = q('pickup-name')?.value;
      if (!currentPickup || currentPickup === 'Seminyak Area') setPickup(DEFAULT_PICKUP_NAME, DEFAULT_PICKUP_COORDS);
      builderState.same_as_pickup = builderState.same_as_pickup !== false;
      if (builderState.same_as_pickup) setDropoffSameAsPickup();
    }
    q('same-as-pickup')?.addEventListener('change', (event) => {
      if (event.target.checked) setDropoffSameAsPickup();
      else setDropoffEditable();
      repaint();
    });
    q('pickup-name')?.addEventListener('change', () => { setPickup(q('pickup-name').value, coordsFromInputs()); repaint(); });
    q('dropoff-name')?.addEventListener('change', () => { setDropoff(q('dropoff-name').value, [Number(q('dropoff-lng')?.value || coordsFromInputs()[0]), Number(q('dropoff-lat')?.value || coordsFromInputs()[1])]); repaint(); });
    loadGooglePlaces();
    if (typeof window.BDLocationSyncFromState === 'function') window.BDLocationSyncFromState();
    repaint();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();
})();
