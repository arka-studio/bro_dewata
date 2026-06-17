(function(){
  const PICKUP_NAME = 'Away Bali Legian Camakila';
  const PICKUP_PLACE_ID = 'ChIJYXU3hd1G0i0RVsl1kZnCGqgJl';
  const FALLBACK_COORDS = [115.1677, -8.7012];
  const BALI_BOUNDS = { south: -8.90, west: 114.40, north: -8.00, east: 115.75 };

  function byId(id){ return document.getElementById(id); }
  function getState(){ try { return typeof state !== 'undefined' ? state : null; } catch(_) { return null; } }
  function coordinates(lng, lat){ return [Number(lng), Number(lat)]; }
  function setHidden(prefix, lng, lat){
    const lngEl = byId(prefix + '-lng');
    const latEl = byId(prefix + '-lat');
    if(lngEl) lngEl.value = String(lng);
    if(latEl) latEl.value = String(lat);
  }
  function repaint(){
    if(typeof renderRoute === 'function') renderRoute();
    if(typeof renderSummary === 'function') renderSummary();
    if(typeof previewRoute === 'function') previewRoute();
  }
  function setPickup(name, lng, lat){
    const input = byId('pickup-name');
    const safeName = name || PICKUP_NAME;
    const safeLng = Number(lng || FALLBACK_COORDS[0]);
    const safeLat = Number(lat || FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('pickup', safeLng, safeLat);
    const s = getState();
    if(s) s.pickup = { name: safeName, coordinates: coordinates(safeLng, safeLat) };
    if(byId('same-as-pickup')?.checked !== false) setDropoffSameAsPickup();
  }
  function setDropoff(name, lng, lat){
    const input = byId('dropoff-name');
    const safeName = name || 'Drop-off location';
    const safeLng = Number(lng || FALLBACK_COORDS[0]);
    const safeLat = Number(lat || FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('dropoff', safeLng, safeLat);
    const s = getState();
    if(s) {
      s.same_as_pickup = false;
      s.dropoff = { name: safeName, coordinates: coordinates(safeLng, safeLat) };
    }
  }
  function setDropoffSameAsPickup(){
    const s = getState();
    const pickup = s?.pickup || { name: PICKUP_NAME, coordinates: FALLBACK_COORDS };
    const input = byId('dropoff-name');
    if(input){ input.value = 'Same as pickup'; input.disabled = true; }
    setHidden('dropoff', pickup.coordinates[0], pickup.coordinates[1]);
    if(s){ s.same_as_pickup = true; s.dropoff = { name: 'Same as pickup', coordinates: pickup.coordinates }; }
  }
  function makeEditableDropoff(){
    const input = byId('dropoff-name');
    if(input){ input.disabled = false; if(input.value === 'Same as pickup') input.value = ''; input.focus(); }
    const s = getState();
    if(s){ s.same_as_pickup = false; }
  }
  function ensureDropoffCheckbox(){
    const dropInput = byId('dropoff-name');
    if(!dropInput) return;
    const parent = dropInput.closest('label');
    if(!parent) return;
    let checkbox = byId('same-as-pickup');
    if(!checkbox){
      const oldLabel = parent.querySelector(':scope > .label') || parent.querySelector('.label');
      const row = document.createElement('div');
      row.className = 'bd-dropoff-label-row';
      const title = document.createElement('span');
      title.className = 'label';
      title.textContent = 'Drop-off Location';
      const option = document.createElement('label');
      option.className = 'same-as-pickup-option';
      option.innerHTML = '<input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span>';
      if(oldLabel) oldLabel.remove();
      row.appendChild(title);
      row.appendChild(option);
      parent.insertBefore(row, dropInput);
      checkbox = byId('same-as-pickup');
    }
    checkbox.checked = checkbox.checked !== false;
    checkbox.addEventListener('change', function(){
      if(checkbox.checked) setDropoffSameAsPickup();
      else makeEditableDropoff();
      repaint();
    });
  }
  function ensureDropoffHidden(){
    const dropInput = byId('dropoff-name');
    if(!dropInput) return;
    if(!byId('dropoff-lng')){ const input = document.createElement('input'); input.type = 'hidden'; input.id = 'dropoff-lng'; input.value = String(FALLBACK_COORDS[0]); dropInput.insertAdjacentElement('afterend', input); }
    if(!byId('dropoff-lat')){ const input = document.createElement('input'); input.type = 'hidden'; input.id = 'dropoff-lat'; input.value = String(FALLBACK_COORDS[1]); dropInput.insertAdjacentElement('afterend', input); }
  }
  function attachAutocomplete(input, setter){
    if(!input || !window.google?.maps?.places) return;
    const bounds = new google.maps.LatLngBounds(
      new google.maps.LatLng(BALI_BOUNDS.south, BALI_BOUNDS.west),
      new google.maps.LatLng(BALI_BOUNDS.north, BALI_BOUNDS.east)
    );
    const autocomplete = new google.maps.places.Autocomplete(input, {
      bounds,
      strictBounds: false,
      componentRestrictions: { country: 'id' },
      fields: ['place_id','name','formatted_address','geometry','address_components'],
      types: ['geocode','establishment']
    });
    autocomplete.addListener('place_changed', function(){
      const place = autocomplete.getPlace();
      const loc = place && place.geometry && place.geometry.location;
      if(!loc) return;
      setter(place.name || place.formatted_address || input.value, loc.lng(), loc.lat());
      repaint();
    });
  }
  function resolveDefaultPickup(){
    if(!window.google?.maps?.places) { setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1]); return; }
    const service = new google.maps.places.PlacesService(document.createElement('div'));
    service.getDetails({ placeId: PICKUP_PLACE_ID, fields: ['place_id','name','formatted_address','geometry'] }, function(place, status){
      if(status === google.maps.places.PlacesServiceStatus.OK && place?.geometry?.location){
        setPickup(PICKUP_NAME, place.geometry.location.lng(), place.geometry.location.lat());
      }else{
        setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1]);
      }
      repaint();
    });
  }
  function addStyle(){
    if(byId('custom-package-google-places-style')) return;
    const style = document.createElement('style');
    style.id = 'custom-package-google-places-style';
    style.textContent = '.bd-dropoff-label-row{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:8px}.bd-dropoff-label-row .label{margin-bottom:0}.same-as-pickup-option{display:inline-flex;align-items:center;gap:6px;margin:0;color:#3d4a3d;font-size:12px;font-weight:800;white-space:nowrap}.same-as-pickup-option input{width:15px;height:15px;accent-color:#006e2e}.pac-container{z-index:999999!important}';
    document.head.appendChild(style);
  }
  window.initCustomPackagePlacesAutocomplete = function(){
    if(!window.google?.maps?.places) return;
    addStyle();
    ensureDropoffHidden();
    ensureDropoffCheckbox();
    resolveDefaultPickup();
    attachAutocomplete(byId('pickup-name'), setPickup);
    attachAutocomplete(byId('dropoff-name'), setDropoff);
  };
  document.addEventListener('DOMContentLoaded', function(){
    addStyle();
    ensureDropoffHidden();
    ensureDropoffCheckbox();
    setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1]);
    setDropoffSameAsPickup();
  });
})();
