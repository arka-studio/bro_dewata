(function(){
  var PICKUP_NAME = 'Away Bali Legian Camakila';
  var PICKUP_PLACE_ID = 'ChIJYXU3hd1G0i0RVsl1kZnCGqgJl';
  var FALLBACK_COORDS = [115.1677, -8.7012];
  var initialized = false;

  function byId(id){ return document.getElementById(id); }
  function getState(){ try { return typeof state !== 'undefined' ? state : null; } catch(e) { return null; } }
  function html(value){ return String(value || '').replace(/[&<>"']/g, function(ch){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]; }); }
  function money(value){ var number = Number(value || 0); return number > 0 ? 'IDR ' + Math.round(number).toLocaleString('en-US') : 'On request'; }
  function setHidden(prefix, lng, lat){
    var lngEl = byId(prefix + '-lng');
    var latEl = byId(prefix + '-lat');
    if(lngEl) lngEl.value = String(lng);
    if(latEl) latEl.value = String(lat);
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
    style.textContent = '.bd-dropoff-field{min-width:0}.bd-dropoff-label-row{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;min-width:0;white-space:nowrap}.bd-dropoff-label-row .label{display:inline-flex;align-items:center;margin-bottom:0;min-width:0}.same-as-pickup-option{display:inline-flex;align-items:center;gap:6px;margin:0;color:#3d4a3d;font-size:12px;font-weight:800;line-height:1;white-space:nowrap;flex:0 0 auto}.same-as-pickup-option input{width:15px;height:15px;margin:0;accent-color:#006e2e;flex:0 0 auto}.pac-container{z-index:999999!important}@media(max-width:640px){.bd-dropoff-label-row{gap:6px}.same-as-pickup-option{font-size:11px}.bd-dropoff-label-row .label{font-size:10px;letter-spacing:.07em}}@media(max-width:380px){.same-as-pickup-option{font-size:10px;gap:4px}.same-as-pickup-option input{width:13px;height:13px}.bd-dropoff-label-row .label{font-size:9px;letter-spacing:.05em}}';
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

    var parent = null;
    if(dropInput.closest){
      parent = dropInput.closest('.bd-dropoff-field') || dropInput.closest('label');
    }
    if(!parent) parent = dropInput.parentElement;
    if(!parent) return;

    var row = parent.querySelector('.bd-dropoff-label-row');
    var checkbox = byId('same-as-pickup');

    if(!row){
      var oldLabel = null;
      for(var i = 0; i < parent.children.length; i += 1){
        if(parent.children[i].classList && parent.children[i].classList.contains('label')){
          oldLabel = parent.children[i];
          break;
        }
      }
      if(!oldLabel) oldLabel = parent.querySelector('.label');

      row = document.createElement('div');
      row.className = 'bd-dropoff-label-row';
      var title = document.createElement('span');
      title.className = 'label';
      title.textContent = 'Drop-off Location';
      if(oldLabel && oldLabel.parentNode) oldLabel.parentNode.removeChild(oldLabel);
      row.appendChild(title);
      parent.insertBefore(row, dropInput);
    }

    if(!checkbox){
      var option = document.createElement('label');
      option.className = 'same-as-pickup-option';
      option.setAttribute('for', 'same-as-pickup');
      option.innerHTML = '<input id="same-as-pickup" type="checkbox" checked><span>Same as pickup</span>';
      row.appendChild(option);
      checkbox = byId('same-as-pickup');
    }else{
      var existingOption = checkbox.closest ? checkbox.closest('.same-as-pickup-option') : null;
      if(existingOption && existingOption.parentElement !== row) row.appendChild(existingOption);
    }

    if(!checkbox) return;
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
  function patchRenderRoute(){
    if(window.__bdCleanLocationRenderPatched) return;
    window.__bdCleanLocationRenderPatched = true;
    window.renderRoute = function(){
      var s = getState();
      var list = byId('route-list');
      if(!s || !list) return;
      list.innerHTML = '';
      var start = document.createElement('div');
      start.className = 'route-item';
      start.innerHTML = '<div class="node">S</div><div class="route-content"><div class="route-title">Pickup: ' + html((s.pickup && s.pickup.name) || PICKUP_NAME) + '</div><div class="route-sub">Start ' + html(s.start_time || '09:00') + '</div></div>';
      list.appendChild(start);
      (s.selected || []).forEach(function(d, i){
        var ticket = d.ticket_required ? ' • Ticket ' + money(d.adult_ticket_price) + '/adult' : '';
        var item = document.createElement('div');
        item.className = 'route-item';
        item.innerHTML = '<div class="node">' + (i + 1) + '</div><div class="route-content"><div class="route-title">' + html(d.name) + '</div><div class="route-sub">' + html(d.region) + ' • Est. ' + (Math.round(Number(d.estimated_stop_minutes || 90) / 60 * 10) / 10) + 'h visit' + ticket + '</div></div><button class="remove-btn" data-slug="' + html(d.slug) + '"><span class="material-symbols-outlined">close</span></button>';
        list.appendChild(item);
      });
      var customDropoff = s.same_as_pickup === false;
      var endName = customDropoff ? ((s.dropoff && s.dropoff.name) || 'Drop-off location') : 'Same as pickup';
      var endSub = customDropoff ? 'Private route ends at selected drop-off' : 'Private route ends at pickup area';
      var end = document.createElement('div');
      end.className = 'route-item';
      end.innerHTML = '<div class="node">E</div><div class="route-content"><div class="route-title">Drop-off: ' + html(endName) + '</div><div class="route-sub">' + endSub + '</div></div>';
      list.appendChild(end);
      if(byId('selected-count')) byId('selected-count').textContent = (s.selected || []).length + ' stops selected';
      if(byId('summary-stops')) byId('summary-stops').textContent = (s.selected || []).length + ' stops';
    };
  }
  function patchRoutePreviewPayload(){
    if(window.__bdCleanLocationFetchPatched) return;
    window.__bdCleanLocationFetchPatched = true;
    var originalFetch = window.fetch.bind(window);
    window.fetch = function(input, init){
      var url = typeof input === 'string' ? input : (input && input.url) || '';
      if(url.indexOf('/api/packages/custom/route-preview') !== -1 && init && init.body){
        try{
          var s = getState();
          var body = JSON.parse(init.body);
          var same = !s || s.same_as_pickup !== false;
          body.pickup_location = (s && s.pickup) || { name: PICKUP_NAME, coordinates: FALLBACK_COORDS };
          body.same_as_pickup = same;
          body.dropoff_location = same ? null : ((s && s.dropoff) || null);
          init = Object.assign({}, init, { body: JSON.stringify(body) });
        }catch(e){}
      }
      return originalFetch(input, init);
    };
  }
  function repaint(){
    if(typeof renderRoute === 'function') renderRoute();
    if(typeof renderSummary === 'function') renderSummary();
    if(typeof previewRoute === 'function') previewRoute();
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
    patchRenderRoute();
    patchRoutePreviewPayload();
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
    patchRenderRoute();
    patchRoutePreviewPayload();
    setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1]);
    setDropoffSameAsPickup();
    repaint();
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
