(function(){
  var PICKUP_NAME = 'Away Bali Legian Camakila';
  var PICKUP_PLACE_ID = 'ChIJYXU3hd1G0i0RVsl1kZnCGqgJl';
  var FALLBACK_COORDS = [115.1677, -8.7012];
  var initialized = false;

  function byId(id){ return document.getElementById(id); }
  function getState(){ try { return typeof state !== 'undefined' ? state : null; } catch(e) { return null; } }
  function setHidden(prefix, lng, lat){
    var lngEl = byId(prefix + '-lng');
    var latEl = byId(prefix + '-lat');
    if(lngEl) lngEl.value = String(lng);
    if(latEl) latEl.value = String(lat);
  }
  function repaint(){
    if(typeof renderRoute === 'function') renderRoute();
    if(typeof renderSummary === 'function') renderSummary();
    if(typeof previewRoute === 'function') previewRoute();
  }
  function setPickup(name, lng, lat){
    var input = byId('pickup-name');
    var safeName = name || PICKUP_NAME;
    var safeLng = Number(lng || FALLBACK_COORDS[0]);
    var safeLat = Number(lat || FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('pickup', safeLng, safeLat);
    var s = getState();
    if(s) s.pickup = { name: safeName, coordinates: [safeLng, safeLat] };
    var same = byId('same-as-pickup');
    if(!same || same.checked !== false) setDropoffSameAsPickup();
  }
  function setDropoff(name, lng, lat){
    var input = byId('dropoff-name');
    var safeName = name || 'Drop-off location';
    var safeLng = Number(lng || FALLBACK_COORDS[0]);
    var safeLat = Number(lat || FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('dropoff', safeLng, safeLat);
    var s = getState();
    if(s){
      s.same_as_pickup = false;
      s.dropoff = { name: safeName, coordinates: [safeLng, safeLat] };
    }
  }
  function setDropoffSameAsPickup(){
    var s = getState();
    var pickup = s && s.pickup ? s.pickup : { name: PICKUP_NAME, coordinates: FALLBACK_COORDS };
    var input = byId('dropoff-name');
    if(input){ input.value = 'Same as pickup'; input.disabled = true; }
    setHidden('dropoff', pickup.coordinates[0], pickup.coordinates[1]);
    if(s){ s.same_as_pickup = true; s.dropoff = { name: 'Same as pickup', coordinates: pickup.coordinates }; }
  }
  function makeEditableDropoff(){
    var input = byId('dropoff-name');
    if(input){ input.disabled = false; if(input.value === 'Same as pickup') input.value = ''; input.focus(); }
    var s = getState();
    if(s) s.same_as_pickup = false;
  }
  function ensureStyle(){
    if(byId('custom-package-google-places-style')) return;
    var style = document.createElement('style');
    style.id = 'custom-package-google-places-style';
    style.textContent = '.bd-dropoff-label-row{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:8px}.bd-dropoff-label-row .label{margin-bottom:0}.same-as-pickup-option{display:inline-flex;align-items:center;gap:6px;margin:0;color:#3d4a3d;font-size:12px;font-weight:800;white-space:nowrap}.same-as-pickup-option input{width:15px;height:15px;accent-color:#006e2e}.pac-container{z-index:999999!important}';
    document.head.appendChild(style);
  }
  function ensureDropoffHidden(){
    var dropInput = byId('dropoff-name');
    if(!dropInput) return;
    if(!byId('dropoff-lng')){ var lng = document.createElement('input'); lng.type = 'hidden'; lng.id = 'dropoff-lng'; lng.value = String(FALLBACK_COORDS[0]); dropInput.insertAdjacentElement('afterend', lng); }
    if(!byId('dropoff-lat')){ var lat = document.createElement('input'); lat.type = 'hidden'; lat.id = 'dropoff-lat'; lat.value = String(FALLBACK_COORDS[1]); dropInput.insertAdjacentElement('afterend', lat); }
  }
  function ensureDropoffCheckbox(){
    var dropInput = byId('dropoff-name');
    if(!dropInput) return;
    var parent = dropInput.closest ? dropInput.closest('label') : dropInput.parentElement;
    if(!parent) return;
    var checkbox = byId('same-as-pickup');
    if(!checkbox){
      var oldLabel = parent.querySelector('.label');
      var row = document.createElement('div');
      row.className = 'bd-dropoff-label-row';
      var title = document.createElement('span');
      title.className = 'label';
      title.textContent = 'Drop-off Location';
      var option = document.createElement('label');
      option.className = 'same-as-pickup-option';
      option.innerHTML = '<input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span>';
      if(oldLabel) oldLabel.parentNode.removeChild(oldLabel);
      row.appendChild(title);
      row.appendChild(option);
      parent.insertBefore(row, dropInput);
      checkbox = byId('same-as-pickup');
    }
    checkbox.checked = checkbox.checked !== false;
    if(!checkbox.dataset.bdBound){
      checkbox.dataset.bdBound = '1';
      checkbox.addEventListener('change', function(){
        if(checkbox.checked) setDropoffSameAsPickup();
        else makeEditableDropoff();
        repaint();
      });
    }
  }
  function attachAutocomplete(input, setter){
    if(!input || !window.google || !google.maps || !google.maps.places) return;
    if(input.dataset.bdPlacesBound === '1') return;
    input.dataset.bdPlacesBound = '1';
    var bounds = new google.maps.LatLngBounds(
      new google.maps.LatLng(-8.90, 114.40),
      new google.maps.LatLng(-8.00, 115.75)
    );
    var autocomplete = new google.maps.places.Autocomplete(input, {
      bounds: bounds,
      strictBounds: false,
      componentRestrictions: { country: 'id' },
      fields: ['place_id','name','formatted_address','geometry','address_components'],
      types: ['geocode','establishment']
    });
    autocomplete.addListener('place_changed', function(){
      var place = autocomplete.getPlace();
      var loc = place && place.geometry && place.geometry.location;
      if(!loc) return;
      setter(place.name || place.formatted_address || input.value, loc.lng(), loc.lat());
      repaint();
    });
  }
  function resolveDefaultPickup(){
    if(!window.google || !google.maps || !google.maps.places){ setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1]); return; }
    var service = new google.maps.places.PlacesService(document.createElement('div'));
    service.getDetails({ placeId: PICKUP_PLACE_ID, fields: ['place_id','name','formatted_address','geometry'] }, function(place, status){
      if(status === google.maps.places.PlacesServiceStatus.OK && place && place.geometry && place.geometry.location){
        setPickup(PICKUP_NAME, place.geometry.location.lng(), place.geometry.location.lat());
      }else{
        setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1]);
      }
      repaint();
    });
  }
  function initAutocomplete(){
    if(!window.google || !google.maps || !google.maps.places) return false;
    ensureStyle();
    ensureDropoffHidden();
    ensureDropoffCheckbox();
    attachAutocomplete(byId('pickup-name'), setPickup);
    attachAutocomplete(byId('dropoff-name'), setDropoff);
    if(!initialized){
      initialized = true;
      resolveDefaultPickup();
    }
    return true;
  }
  window.initCustomPackagePlacesAutocomplete = initAutocomplete;
  function bootBase(){
    ensureStyle();
    ensureDropoffHidden();
    ensureDropoffCheckbox();
    setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1]);
    setDropoffSameAsPickup();
    initAutocomplete();
    var attempts = 0;
    var timer = window.setInterval(function(){
      attempts += 1;
      if(initAutocomplete() || attempts > 80) window.clearInterval(timer);
    }, 250);
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bootBase, { once: true });
  else bootBase();
})();
