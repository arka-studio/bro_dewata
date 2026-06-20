(function(){
  var PICKUP_NAME = 'Away Bali Legian Camakila';
  var PICKUP_PLACE_ID = 'ChIJYXU3hd1G0i0RVsl1kZnCGqgJl';
  var FALLBACK_COORDS = [115.1677, -8.7012];
  var initialized = false;

  function byId(id){ return document.getElementById(id); }
  function getState(){ try { return typeof state !== 'undefined' ? state : null; } catch(e) { return null; } }
  function getMapboxToken(){ try { return typeof MAPBOX_TOKEN !== 'undefined' ? MAPBOX_TOKEN : ''; } catch(e) { return ''; } }
  function getWhatsappNumber(){ try { return typeof WHATSAPP_NUMBER !== 'undefined' ? WHATSAPP_NUMBER : ''; } catch(e) { return ''; } }
  function html(value){ return String(value || '').replace(/[&<>"']/g, function(ch){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]; }); }
  function money(value){ var number = Number(value || 0); return number > 0 ? 'IDR ' + Math.round(number).toLocaleString('en-US') : 'On request'; }
  function toNumber(value, fallback){
    var number = Number(value);
    return Number.isFinite(number) ? number : fallback;
  }
  function validCoords(coords){
    return Array.isArray(coords) && coords.length >= 2 && Number.isFinite(Number(coords[0])) && Number.isFinite(Number(coords[1]));
  }
  function sameCoords(a, b){
    return validCoords(a) && validCoords(b) && Math.abs(Number(a[0]) - Number(b[0])) < 0.000001 && Math.abs(Number(a[1]) - Number(b[1])) < 0.000001;
  }
  function ensureHiddenAfter(anchor, id){
    if(byId(id)) return byId(id);
    if(!anchor) return null;
    var input = document.createElement('input');
    input.type = 'hidden';
    input.id = id;
    anchor.insertAdjacentElement('afterend', input);
    return input;
  }
  function setHidden(prefix, lng, lat, placeId){
    var input = byId(prefix + '-name');
    var latEl = ensureHiddenAfter(input, prefix + '-lat');
    var lngEl = ensureHiddenAfter(input, prefix + '-lng');
    var placeEl = ensureHiddenAfter(input, prefix + '-place-id');
    if(lngEl) lngEl.value = String(lng);
    if(latEl) latEl.value = String(lat);
    if(placeEl && placeId !== undefined) placeEl.value = placeId || '';
  }
  function isSameAsPickup(){
    var same = byId('same-as-pickup');
    return !same || same.checked !== false;
  }
  function placeDisplayName(place, input){
    return (place && (place.name || place.formatted_address)) || (input && input.value) || '';
  }
  function syncDropoffInputState(){
    var input = byId('dropoff-name');
    if(!input) return;
    var same = isSameAsPickup();
    input.disabled = same;
    input.setAttribute('aria-disabled', same ? 'true' : 'false');
    if(same && input.value !== 'Same as pickup') input.value = 'Same as pickup';
  }
  function setPickup(name, lng, lat, placeId){
    var input = byId('pickup-name');
    var safeName = name || PICKUP_NAME;
    var safeLng = toNumber(lng, FALLBACK_COORDS[0]);
    var safeLat = toNumber(lat, FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('pickup', safeLng, safeLat, placeId);
    var s = getState();
    if(s) s.pickup = { name: safeName, coordinates: [safeLng, safeLat], place_id: placeId || byId('pickup-place-id')?.value || '' };
    if(isSameAsPickup()) setDropoffSameAsPickup();
  }
  function setDropoff(name, lng, lat, placeId){
    if(isSameAsPickup()) return;
    var input = byId('dropoff-name');
    var safeName = name || 'Drop-off location';
    var safeLng = toNumber(lng, FALLBACK_COORDS[0]);
    var safeLat = toNumber(lat, FALLBACK_COORDS[1]);
    if(input) input.value = safeName;
    setHidden('dropoff', safeLng, safeLat, placeId);
    var s = getState();
    if(s){
      s.same_as_pickup = false;
      s.dropoff = { name: safeName, coordinates: [safeLng, safeLat], place_id: placeId || byId('dropoff-place-id')?.value || '' };
    }
  }
  function setDropoffSameAsPickup(){
    var s = getState();
    var pickup = s && s.pickup ? s.pickup : { name: PICKUP_NAME, coordinates: FALLBACK_COORDS, place_id: PICKUP_PLACE_ID };
    var pickupCoords = validCoords(pickup.coordinates) ? pickup.coordinates : FALLBACK_COORDS;
    var input = byId('dropoff-name');
    if(input){
      input.value = 'Same as pickup';
      input.disabled = true;
      input.setAttribute('aria-disabled', 'true');
    }
    setHidden('dropoff', pickupCoords[0], pickupCoords[1], pickup.place_id || byId('pickup-place-id')?.value || '');
    if(s){
      s.same_as_pickup = true;
      s.dropoff = { name: 'Same as pickup', coordinates: [Number(pickupCoords[0]), Number(pickupCoords[1])], place_id: pickup.place_id || byId('pickup-place-id')?.value || '' };
    }
  }
  function makeEditableDropoff(){
    var input = byId('dropoff-name');
    if(input){
      input.disabled = false;
      input.setAttribute('aria-disabled', 'false');
      if(input.value === 'Same as pickup') input.value = '';
      input.focus();
    }
    setHidden('dropoff', '', '', '');
    var s = getState();
    if(s){
      s.same_as_pickup = false;
      s.dropoff = null;
    }
    ensureDropoffAutocomplete();
  }
  function ensureStyle(){
    if(byId('custom-package-google-places-style')) return;
    var style = document.createElement('style');
    style.id = 'custom-package-google-places-style';
    style.textContent = '.bd-dropoff-field{min-width:0}.bd-dropoff-label-row{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;min-width:0;white-space:nowrap}.bd-dropoff-label-row .label{display:inline-flex;align-items:center;margin-bottom:0;min-width:0}.same-as-pickup-option{display:inline-flex;align-items:center;gap:6px;margin:0;color:#3d4a3d;font-size:12px;font-weight:800;line-height:1;white-space:nowrap;flex:0 0 auto}.same-as-pickup-option input{width:15px;height:15px;margin:0;accent-color:#006e2e;flex:0 0 auto}.pac-container{z-index:999999!important}@media(max-width:640px){.bd-dropoff-label-row{gap:6px}.same-as-pickup-option{font-size:11px}.bd-dropoff-label-row .label{font-size:10px;letter-spacing:.07em}}@media(max-width:380px){.same-as-pickup-option{font-size:10px;gap:4px}.same-as-pickup-option input{width:13px;height:13px}.bd-dropoff-label-row .label{font-size:9px;letter-spacing:.05em}}';
    document.head.appendChild(style);
  }
  function ensureLocationHiddenInputs(){
    var pickupInput = byId('pickup-name');
    var dropInput = byId('dropoff-name');
    ensureHiddenAfter(pickupInput, 'pickup-lng');
    ensureHiddenAfter(pickupInput, 'pickup-lat');
    ensureHiddenAfter(pickupInput, 'pickup-place-id');
    ensureHiddenAfter(dropInput, 'dropoff-lng');
    ensureHiddenAfter(dropInput, 'dropoff-lat');
    ensureHiddenAfter(dropInput, 'dropoff-place-id');
    if(byId('dropoff-lng') && !byId('dropoff-lng').value) byId('dropoff-lng').value = String(FALLBACK_COORDS[0]);
    if(byId('dropoff-lat') && !byId('dropoff-lat').value) byId('dropoff-lat').value = String(FALLBACK_COORDS[1]);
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
    syncDropoffInputState();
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
      var endName = customDropoff ? ((s.dropoff && s.dropoff.name) || byId('dropoff-name')?.value || 'Drop-off location') : 'Same as pickup';
      var endSub = customDropoff ? 'Private route ends at selected drop-off' : 'Private route ends at pickup area';
      var end = document.createElement('div');
      end.className = 'route-item';
      end.innerHTML = '<div class="node">E</div><div class="route-content"><div class="route-title">Drop-off: ' + html(endName) + '</div><div class="route-sub">' + endSub + '</div></div>';
      list.appendChild(end);
      if(byId('selected-count')) byId('selected-count').textContent = (s.selected || []).length + ' stops selected';
      if(byId('summary-stops')) byId('summary-stops').textContent = (s.selected || []).length + ' stops';
    };
  }
  function patchRenderSummary(){
    if(window.__bdCleanLocationSummaryPatched) return;
    window.__bdCleanLocationSummaryPatched = true;
    var original = window.renderSummary;
    window.renderSummary = function(){
      if(typeof original === 'function') original();
      var s = getState();
      var link = byId('wa-link');
      if(!s || !link) return;
      var total = byId('summary-total')?.textContent || 'On request';
      var dropoffName = s.same_as_pickup === false ? ((s.dropoff && s.dropoff.name) || byId('dropoff-name')?.value || 'Drop-off location') : 'Same as pickup';
      var msg = 'Hi Bro Dewata! I want to request a custom Bali package. Date: ' + (s.date || '') + ' ' + (s.start_time || '') + '. Pickup: ' + ((s.pickup && s.pickup.name) || PICKUP_NAME) + '. Drop-off: ' + dropoffName + '. Destinations: ' + ((s.selected || []).map(function(d){ return d.name; }).join(', ')) + '. Estimate: ' + total + '.';
      var number = getWhatsappNumber();
      if(number) link.href = 'https://wa.me/' + number + '?text=' + encodeURIComponent(msg);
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
          body.pickup_location = (s && s.pickup) || { name: PICKUP_NAME, coordinates: FALLBACK_COORDS, place_id: byId('pickup-place-id')?.value || '' };
          body.same_as_pickup = same;
          body.dropoff_location = same ? null : ((s && s.dropoff) || null);
          init = Object.assign({}, init, { body: JSON.stringify(body) });
        }catch(e){}
      }
      return originalFetch(input, init);
    };
  }
  function routePoints(s){
    var pickup = s && s.pickup && validCoords(s.pickup.coordinates) ? s.pickup.coordinates : FALLBACK_COORDS;
    var points = [[Number(pickup[0]), Number(pickup[1])]];
    (s && s.selected || []).forEach(function(d){
      if(validCoords(d.coordinates)) points.push([Number(d.coordinates[0]), Number(d.coordinates[1])]);
    });
    var endpoint = null;
    if(s && s.same_as_pickup === false && s.dropoff && validCoords(s.dropoff.coordinates)) endpoint = s.dropoff.coordinates;
    else endpoint = pickup;
    if(validCoords(endpoint)) points.push([Number(endpoint[0]), Number(endpoint[1])]);
    return points;
  }
  function patchDrawMap(){
    if(window.__bdCleanLocationMapPatched) return;
    window.__bdCleanLocationMapPatched = true;
    var bdMap = null;
    var bdMarkers = [];
    window.drawMap = function(geometry){
      var el = byId('map');
      var token = getMapboxToken();
      var s = getState();
      if(!el) return;
      if(!token){
        el.classList.add('empty');
        el.textContent = 'Mapbox token is not configured yet.';
        return;
      }
      if(!window.mapboxgl) return;
      var points = routePoints(s);
      if(!bdMap){
        el.classList.remove('empty');
        el.textContent = '';
        mapboxgl.accessToken = token;
        bdMap = new mapboxgl.Map({container:'map', style:'mapbox://styles/mapbox/streets-v12', center:points[0] || FALLBACK_COORDS, zoom:10});
        bdMap.addControl(new mapboxgl.NavigationControl({showCompass:false}));
      }
      bdMarkers.forEach(function(marker){ marker.remove(); });
      bdMarkers = [];
      points.forEach(function(point, index){
        if(!validCoords(point)) return;
        var markerColor = index === 0 ? '#006e2e' : (index === points.length - 1 && !sameCoords(point, points[0]) ? '#f59e0b' : '#00b14f');
        bdMarkers.push(new mapboxgl.Marker({color:markerColor}).setLngLat(point).addTo(bdMap));
      });
      function update(){
        if(geometry){
          if(!bdMap.getSource('route')){
            bdMap.addSource('route', {type:'geojson', data:{type:'Feature', geometry:geometry}});
            bdMap.addLayer({id:'route-line', type:'line', source:'route', paint:{'line-color':'#00b14f','line-width':5,'line-opacity':.9}});
          }else{
            bdMap.getSource('route').setData({type:'Feature', geometry:geometry});
          }
        }else if(bdMap.getLayer('route-line') && bdMap.getSource('route')){
          bdMap.removeLayer('route-line');
          bdMap.removeSource('route');
        }
        if(points.length){
          var bounds = new mapboxgl.LngLatBounds();
          points.forEach(function(point){ if(validCoords(point)) bounds.extend(point); });
          if(points.length === 1 || points.every(function(point){ return sameCoords(point, points[0]); })) bdMap.setCenter(points[0]);
          else bdMap.fitBounds(bounds, {padding:60, maxZoom:12});
        }
      }
      if(bdMap.loaded()) update();
      else bdMap.once('load', update);
    };
  }
  function repaint(){
    if(typeof renderRoute === 'function') renderRoute();
    if(typeof renderSummary === 'function') renderSummary();
    if(typeof previewRoute === 'function') previewRoute();
  }
  function attachAutocomplete(input, setter, options){
    if(!input || !window.google || !google.maps || !google.maps.places) return false;
    if(input.dataset.bdPlacesBound === '1') return true;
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
    input.__bdAutocomplete = autocomplete;
    autocomplete.addListener('place_changed', function(){
      if(options && options.dropoff && isSameAsPickup()) return;
      if(input.disabled) return;
      var place = autocomplete.getPlace();
      var loc = place && place.geometry && place.geometry.location;
      if(!loc) return;
      setter(placeDisplayName(place, input), loc.lng(), loc.lat(), place.place_id || '');
      repaint();
    });
    input.addEventListener('input', function(){
      var placeInput = byId((options && options.dropoff ? 'dropoff' : 'pickup') + '-place-id');
      if(placeInput) placeInput.value = '';
    });
    return true;
  }
  function ensureDropoffAutocomplete(){
    if(isSameAsPickup()) return false;
    return attachAutocomplete(byId('dropoff-name'), setDropoff, {dropoff:true});
  }
  function resolveDefaultPickup(){
    if(!window.google || !google.maps || !google.maps.places){ setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1], PICKUP_PLACE_ID); return; }
    var service = new google.maps.places.PlacesService(document.createElement('div'));
    service.getDetails({ placeId: PICKUP_PLACE_ID, fields: ['place_id','name','formatted_address','geometry'] }, function(place, status){
      if(status === google.maps.places.PlacesServiceStatus.OK && place && place.geometry && place.geometry.location){
        setPickup(PICKUP_NAME, place.geometry.location.lng(), place.geometry.location.lat(), place.place_id || PICKUP_PLACE_ID);
      }else{
        setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1], PICKUP_PLACE_ID);
      }
      repaint();
    });
  }
  function initAutocomplete(){
    if(!window.google || !google.maps || !google.maps.places) return false;
    ensureStyle();
    ensureLocationHiddenInputs();
    ensureDropoffCheckbox();
    patchRenderRoute();
    patchRenderSummary();
    patchRoutePreviewPayload();
    patchDrawMap();
    attachAutocomplete(byId('pickup-name'), setPickup, {dropoff:false});
    ensureDropoffAutocomplete();
    if(!initialized){
      initialized = true;
      resolveDefaultPickup();
    }
    return true;
  }
  window.initCustomPackagePlacesAutocomplete = initAutocomplete;
  function bootBase(){
    ensureStyle();
    ensureLocationHiddenInputs();
    ensureDropoffCheckbox();
    patchRenderRoute();
    patchRenderSummary();
    patchRoutePreviewPayload();
    patchDrawMap();
    setPickup(PICKUP_NAME, FALLBACK_COORDS[0], FALLBACK_COORDS[1], PICKUP_PLACE_ID);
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
