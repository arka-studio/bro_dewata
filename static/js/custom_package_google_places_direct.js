(function(){
  var PICKUP_NAME = 'Away Bali Legian Camakila';
  var PICKUP_PLACE_ID = 'ChIJYXU3hd1G0i0RVsl1kZnCGqgJl';
  var FALLBACK_COORDS = [115.1677, -8.7012];
  var initialized = false;

  function q(id){ return document.getElementById(id); }
  function getState(){ try { return typeof state !== 'undefined' ? state : null; } catch(_) { return null; } }
  function esc(value){ return String(value || '').replace(/[&<>"']/g, function(ch){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]; }); }
  function num(value, fallback){ var n = Number(value); return Number.isFinite(n) ? n : fallback; }
  function validCoords(coords){ return Array.isArray(coords) && coords.length >= 2 && Number.isFinite(Number(coords[0])) && Number.isFinite(Number(coords[1])); }
  function sameChecked(){ var same = q('same-as-pickup'); return !same || same.checked !== false; }
  function ensureHidden(anchor, id){
    var existing = q(id);
    if(existing) return existing;
    if(!anchor) return null;
    var input = document.createElement('input');
    input.type = 'hidden';
    input.id = id;
    anchor.insertAdjacentElement('afterend', input);
    return input;
  }
  function setHidden(prefix, lng, lat, placeId){
    var anchor = q(prefix + '-name');
    var lngEl = ensureHidden(anchor, prefix + '-lng');
    var latEl = ensureHidden(anchor, prefix + '-lat');
    var placeEl = ensureHidden(anchor, prefix + '-place-id');
    if(lngEl) lngEl.value = lng === '' ? '' : String(lng);
    if(latEl) latEl.value = lat === '' ? '' : String(lat);
    if(placeEl && placeId !== undefined) placeEl.value = placeId || '';
  }
  function ensureStyle(){
    if(q('bd-places-direct-style')) return;
    var style = document.createElement('style');
    style.id = 'bd-places-direct-style';
    style.textContent = '.pac-container{z-index:999999!important}.bd-dropoff-label-row{display:flex!important;align-items:center!important;justify-content:space-between!important;gap:8px!important;margin-bottom:8px!important;white-space:nowrap!important}.bd-dropoff-label-row .label{margin-bottom:0!important}.same-as-pickup-option{display:inline-flex!important;align-items:center!important;gap:6px!important;margin:0!important;font-size:12px!important;font-weight:800!important;white-space:nowrap!important}.same-as-pickup-option input{width:15px!important;height:15px!important;margin:0!important;accent-color:#006e2e!important}';
    document.head.appendChild(style);
  }
  function ensureLocationFields(){
    ensureHidden(q('pickup-name'), 'pickup-lng');
    ensureHidden(q('pickup-name'), 'pickup-lat');
    ensureHidden(q('pickup-name'), 'pickup-place-id');
    ensureHidden(q('dropoff-name'), 'dropoff-lng');
    ensureHidden(q('dropoff-name'), 'dropoff-lat');
    ensureHidden(q('dropoff-name'), 'dropoff-place-id');
  }
  function ensureDropoffCheckbox(){
    var dropInput = q('dropoff-name');
    if(!dropInput) return;
    var parent = dropInput.closest ? (dropInput.closest('.bd-dropoff-field') || dropInput.closest('label')) : dropInput.parentElement;
    if(!parent) parent = dropInput.parentElement;
    if(!parent) return;
    var row = parent.querySelector('.bd-dropoff-label-row');
    if(!row){
      row = document.createElement('div');
      row.className = 'bd-dropoff-label-row';
      var title = parent.querySelector('.label') || document.createElement('span');
      title.className = 'label';
      title.textContent = 'Drop-off Location';
      if(title.parentNode) title.parentNode.removeChild(title);
      row.appendChild(title);
      parent.insertBefore(row, dropInput);
    }
    var same = q('same-as-pickup');
    if(!same){
      var option = document.createElement('label');
      option.className = 'same-as-pickup-option';
      option.innerHTML = '<input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span>';
      row.appendChild(option);
      same = q('same-as-pickup');
    }
    if(same && !same.dataset.bdPlacesBound){
      same.dataset.bdPlacesBound = '1';
      same.addEventListener('change', function(){
        if(same.checked) setDropoffSameAsPickup(); else enableDropoff();
        repaint();
      });
    }
  }
  function setPickup(name, lng, lat, placeId){
    var input = q('pickup-name');
    var safeName = name || PICKUP_NAME;
    var safeLng = num(lng, FALLBACK_COORDS[0]);
    var safeLat = num(lat, FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('pickup', safeLng, safeLat, placeId || PICKUP_PLACE_ID);
    var s = getState();
    if(s) s.pickup = {name:safeName, coordinates:[safeLng, safeLat], place_id: placeId || PICKUP_PLACE_ID};
    if(sameChecked()) setDropoffSameAsPickup();
  }
  function setDropoffSameAsPickup(){
    var s = getState();
    var pickup = s && s.pickup && validCoords(s.pickup.coordinates) ? s.pickup : {name:PICKUP_NAME, coordinates:FALLBACK_COORDS, place_id:PICKUP_PLACE_ID};
    var input = q('dropoff-name');
    var same = q('same-as-pickup');
    if(same) same.checked = true;
    if(input){ input.value = 'Same as pickup'; input.disabled = true; input.setAttribute('aria-disabled', 'true'); }
    setHidden('dropoff', pickup.coordinates[0], pickup.coordinates[1], pickup.place_id || q('pickup-place-id')?.value || '');
    if(s){ s.same_as_pickup = true; s.dropoff = {name:'Same as pickup', coordinates:[Number(pickup.coordinates[0]), Number(pickup.coordinates[1])], place_id: pickup.place_id || ''}; }
  }
  function enableDropoff(){
    var input = q('dropoff-name');
    if(input){ input.disabled = false; input.setAttribute('aria-disabled', 'false'); if(input.value === 'Same as pickup') input.value = ''; input.focus(); }
    setHidden('dropoff', '', '', '');
    var s = getState();
    if(s){ s.same_as_pickup = false; s.dropoff = null; }
  }
  function setDropoff(name, lng, lat, placeId){
    if(sameChecked()) return;
    var input = q('dropoff-name');
    var safeName = name || 'Drop-off location';
    var safeLng = num(lng, FALLBACK_COORDS[0]);
    var safeLat = num(lat, FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('dropoff', safeLng, safeLat, placeId || '');
    var s = getState();
    if(s){ s.same_as_pickup = false; s.dropoff = {name:safeName, coordinates:[safeLng, safeLat], place_id: placeId || ''}; }
  }
  function patchRenderRoute(){
    if(window.__bdPlacesRenderRoutePatched) return;
    window.__bdPlacesRenderRoutePatched = true;
    window.renderRoute = function(){
      var s = getState();
      var list = q('route-list');
      if(!s || !list) return;
      list.innerHTML = '';
      var start = document.createElement('div');
      start.className = 'route-item';
      start.innerHTML = '<div class="node">S</div><div class="route-content"><div class="route-title">Pickup: ' + esc((s.pickup && s.pickup.name) || PICKUP_NAME) + '</div><div class="route-sub">Start ' + esc(s.start_time || '09:00') + '</div></div>';
      list.appendChild(start);
      (s.selected || []).forEach(function(d, i){
        var item = document.createElement('div');
        var ticket = d.ticket_required ? ' • Ticket ' + (Number(d.adult_ticket_price || 0) ? 'IDR ' + Math.round(Number(d.adult_ticket_price)).toLocaleString('en-US') : 'On request') + '/adult' : '';
        item.className = 'route-item';
        item.innerHTML = '<div class="node">' + (i + 1) + '</div><div class="route-content"><div class="route-title">' + esc(d.name) + '</div><div class="route-sub">' + esc(d.region || '') + ' • Est. ' + (Math.round(Number(d.estimated_stop_minutes || 90) / 60 * 10) / 10) + 'h visit' + ticket + '</div></div><button class="remove-btn" data-slug="' + esc(d.slug) + '"><span class="material-symbols-outlined">close</span></button>';
        list.appendChild(item);
      });
      var custom = s.same_as_pickup === false;
      var endName = custom ? ((s.dropoff && s.dropoff.name) || q('dropoff-name')?.value || 'Drop-off location') : 'Same as pickup';
      var end = document.createElement('div');
      end.className = 'route-item';
      end.innerHTML = '<div class="node">E</div><div class="route-content"><div class="route-title">Drop-off: ' + esc(endName) + '</div><div class="route-sub">' + (custom ? 'Private route ends at selected drop-off' : 'Private route ends at pickup area') + '</div></div>';
      list.appendChild(end);
      if(q('selected-count')) q('selected-count').textContent = (s.selected || []).length + ' stops selected';
      if(q('summary-stops')) q('summary-stops').textContent = (s.selected || []).length + ' stops';
    };
  }
  function patchRoutePreviewPayload(){
    if(window.__bdPlacesFetchPatched) return;
    window.__bdPlacesFetchPatched = true;
    var originalFetch = window.fetch.bind(window);
    window.fetch = function(input, init){
      var url = typeof input === 'string' ? input : (input && input.url) || '';
      if(url.indexOf('/api/packages/custom/route-preview') !== -1 && init && init.body){
        try{
          var s = getState();
          var body = JSON.parse(init.body);
          var same = !s || s.same_as_pickup !== false;
          body.pickup_location = (s && s.pickup) || {name:PICKUP_NAME, coordinates:FALLBACK_COORDS, place_id:PICKUP_PLACE_ID};
          body.same_as_pickup = same;
          body.dropoff_location = same ? null : ((s && s.dropoff) || null);
          init = Object.assign({}, init, {body: JSON.stringify(body)});
        }catch(_){ }
      }
      return originalFetch(input, init);
    };
  }
  function repaint(){
    if(typeof window.renderRoute === 'function') window.renderRoute();
    if(typeof window.renderSummary === 'function') window.renderSummary();
    if(typeof window.previewRoute === 'function') window.previewRoute();
  }
  function attachAutocomplete(input, setter, isDropoff){
    if(!input || !window.google || !google.maps || !google.maps.places) return false;
    if(input.dataset.bdGooglePlacesBound === '1') return true;
    input.dataset.bdGooglePlacesBound = '1';
    var bounds = new google.maps.LatLngBounds(new google.maps.LatLng(-8.90, 114.40), new google.maps.LatLng(-8.00, 115.75));
    var autocomplete = new google.maps.places.Autocomplete(input, {
      bounds: bounds,
      strictBounds: false,
      componentRestrictions: {country: 'id'},
      fields: ['place_id', 'name', 'formatted_address', 'geometry'],
      types: ['geocode', 'establishment']
    });
    autocomplete.addListener('place_changed', function(){
      if(isDropoff && sameChecked()) return;
      if(input.disabled) return;
      var place = autocomplete.getPlace();
      var loc = place && place.geometry && place.geometry.location;
      if(!loc) return;
      setter(place.name || place.formatted_address || input.value, loc.lng(), loc.lat(), place.place_id || '');
      repaint();
    });
    return true;
  }
  function initPlaces(){
    if(!window.google || !google.maps || !google.maps.places) return false;
    ensureStyle();
    ensureLocationFields();
    ensureDropoffCheckbox();
    patchRenderRoute();
    patchRoutePreviewPayload();
    attachAutocomplete(q('pickup-name'), setPickup, false);
    attachAutocomplete(q('dropoff-name'), setDropoff, true);
    if(!initialized){ initialized = true; setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1], PICKUP_PLACE_ID); }
    setDropoffSameAsPickup();
    repaint();
    return true;
  }
  window.initCustomPackagePlacesAutocomplete = initPlaces;
  function boot(){
    ensureStyle();
    ensureLocationFields();
    ensureDropoffCheckbox();
    patchRenderRoute();
    patchRoutePreviewPayload();
    setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1], PICKUP_PLACE_ID);
    setDropoffSameAsPickup();
    repaint();
    if(initPlaces()) return;
    var attempts = 0;
    var timer = window.setInterval(function(){ attempts += 1; if(initPlaces() || attempts > 80) window.clearInterval(timer); }, 250);
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, {once:true}); else boot();
})();
