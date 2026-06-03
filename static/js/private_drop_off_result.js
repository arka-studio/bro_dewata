(function () {
  let payload = null;
  let searchResponse = null;
  let activeVehicleTierId = null;
  let pendingMapInit = false;

  function byId(id) { return document.getElementById(id); }
  function money(value) { return 'IDR ' + Math.round(value || 0).toLocaleString('en-US'); }
  function basePrice(tier) {
    const breakdown = (tier && tier.price_breakdown) || {};
    return Number(breakdown.raw_price || breakdown.base_price || tier.price || 0);
  }
  function imageUrl(tier) {
    if (!tier || !tier.cover_url) return '';
    return String(tier.cover_url).startsWith('/') ? tier.cover_url : '/' + tier.cover_url;
  }
  function showError(message) {
    byId('loading-state').classList.add('hidden');
    byId('result-page').classList.add('hidden');
    byId('error-state').classList.remove('hidden');
    if (message) byId('error-message').textContent = message;
  }

  function getActiveVehicle() {
    if (!searchResponse || !Array.isArray(searchResponse.vehicle_options)) return null;
    return searchResponse.vehicle_options.find(v => v.id === activeVehicleTierId) || searchResponse.recommended_tier || searchResponse.vehicle_options[0];
  }

  async function loadSearch() {
    const raw = sessionStorage.getItem('private_drop_off_payload');
    if (!raw) {
      showError('Please start again from the private drop off page.');
      return;
    }
    payload = JSON.parse(raw);

    try {
      const res = await fetch('/api/private-drop-off/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || 'Failed to calculate route');
      searchResponse = data;
      activeVehicleTierId = data.recommended_tier ? data.recommended_tier.id : (data.vehicle_options[0] && data.vehicle_options[0].id);
      sessionStorage.setItem('private_drop_off_search_response', JSON.stringify(searchResponse));
      sessionStorage.setItem('private_drop_off_active_vehicle_tier_id', activeVehicleTierId || '');
      renderPage();
    } catch (err) {
      showError(err.message || 'Failed to calculate route.');
    }
  }

  function renderPage() {
    byId('loading-state').classList.add('hidden');
    byId('result-page').classList.remove('hidden');

    const route = searchResponse.route || {};
    byId('summary-pickup').textContent = route.pickup && route.pickup.name || payload.pickup_name;
    byId('summary-destination').textContent = route.destination && route.destination.name || payload.destination_name;
    byId('summary-date').textContent = payload.date || '-';
    byId('summary-time').textContent = payload.time || '-';
    byId('summary-adults').textContent = (payload.adults || 1) + ' adults';
    byId('summary-luggage').textContent = (payload.luggage || 0) + ' bags';
    byId('route-distance').textContent = route.distance_text || '-';
    byId('route-duration').textContent = route.duration_text || '-';

    renderVehicles();
    if (window.google && google.maps) initPrivateDropOffResultMap();
    else pendingMapInit = true;
  }

  function renderVehicles() {
    const active = getActiveVehicle();
    if (!active) return;
    const recommendedId = searchResponse.recommended_tier && searchResponse.recommended_tier.id;
    const isRecommended = active.id === recommendedId;

    byId('selected-vehicle-card').innerHTML = `
      <div class="bg-primary text-white text-center py-2 text-xs font-extrabold uppercase tracking-wider">${isRecommended ? 'Recommended for your group' : 'Selected vehicle'}</div>
      <div class="p-5 md:p-6">
        <div class="bg-surface-container-low rounded-xl h-36 md:h-44 flex items-center justify-center overflow-hidden mb-5">
          <img src="${imageUrl(active)}" alt="${active.label}" class="max-h-full object-contain">
        </div>
        <h2 class="text-2xl font-extrabold mb-3">${active.label}</h2>
        <div class="flex flex-wrap gap-2 mb-6 text-xs text-on-surface-variant font-semibold">
          <span class="bg-surface-container-low px-3 py-1 rounded-full">Max ${active.max_pax}</span>
          <span class="bg-surface-container-low px-3 py-1 rounded-full">${active.max_luggage} bags</span>
          <span class="bg-surface-container-low px-3 py-1 rounded-full">Private Driver</span>
        </div>
        <div class="flex items-end justify-between gap-4"><div><p class="text-xs uppercase tracking-wide text-on-surface-variant font-bold">Price</p><p class="text-sm text-on-surface-variant">Base transfer</p></div><div class="text-2xl font-extrabold">${money(basePrice(active))}</div></div>
      </div>`;

    byId('other-vehicles').innerHTML = '';
    (searchResponse.vehicle_options || []).forEach(function (tier) {
      if (tier.id === active.id) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'w-full bg-white rounded-xl border border-outline-variant/30 p-4 flex justify-between items-center text-left hover:border-primary transition-all';
      button.innerHTML = `<div><h4 class="font-extrabold">${tier.label}</h4><p class="text-xs text-on-surface-variant font-semibold">Max ${tier.max_pax} pax · ${tier.max_luggage} bags</p><p class="text-xs text-primary font-bold mt-1">Tap to switch</p></div><span class="font-extrabold whitespace-nowrap">${money(basePrice(tier))}</span>`;
      button.addEventListener('click', function () {
        activeVehicleTierId = tier.id;
        sessionStorage.setItem('private_drop_off_active_vehicle_tier_id', activeVehicleTierId);
        renderVehicles();
      });
      byId('other-vehicles').appendChild(button);
    });

    byId('price-summary').innerHTML = `
      <div class="flex justify-between gap-4 text-on-surface-variant"><span>Base Transfer (${active.label})</span><span class="font-bold text-on-surface whitespace-nowrap">${money(basePrice(active))}</span></div>
      <div class="pt-3 border-t border-outline-variant/30 flex justify-between gap-4 text-xl font-extrabold"><span>Total Estimate</span><span class="text-primary whitespace-nowrap">${money(basePrice(active))}</span></div>`;
  }

  window.initPrivateDropOffResultMap = function () {
    if (!searchResponse || !searchResponse.route || !window.google || !google.maps) {
      pendingMapInit = true;
      return;
    }
    pendingMapInit = false;
    const route = searchResponse.route;
    const pickupCoords = route.pickup && route.pickup.location && route.pickup.location.coordinates;
    const destCoords = route.destination && route.destination.location && route.destination.location.coordinates;
    if (!pickupCoords || !destCoords) return;

    const map = new google.maps.Map(byId('route-map'), {
      center: { lat: pickupCoords[1], lng: pickupCoords[0] },
      zoom: 11,
      mapTypeControl: false,
      fullscreenControl: false,
      streetViewControl: false
    });

    const bounds = new google.maps.LatLngBounds();
    const pickup = { lat: pickupCoords[1], lng: pickupCoords[0] };
    const destination = { lat: destCoords[1], lng: destCoords[0] };
    bounds.extend(pickup); bounds.extend(destination);
    new google.maps.Marker({ position: pickup, map: map, label: 'A' });
    new google.maps.Marker({ position: destination, map: map, label: 'B' });

    if (route.encoded_polyline && google.maps.geometry && google.maps.geometry.encoding) {
      const path = google.maps.geometry.encoding.decodePath(route.encoded_polyline);
      path.forEach(function (point) { bounds.extend(point); });
      new google.maps.Polyline({ path: path, geodesic: false, strokeColor: '#00b14f', strokeOpacity: 1, strokeWeight: 5, map: map });
    }
    map.fitBounds(bounds);
  };

  function continueBooking() {
    const active = getActiveVehicle();
    if (!active) return;
    const bookingPayload = {
      service_type: 'private_drop_off',
      transfer_type: 'private_drop_off',
      pickup_place_id: payload.pickup_place_id,
      pickup_name: payload.pickup_name,
      destination_place_id: payload.destination_place_id,
      destination_name: payload.destination_name,
      date: payload.date,
      time: payload.time,
      adults: payload.adults,
      luggage: payload.luggage,
      notes: payload.notes || '',
      selected_stop_place_ids: [],
      active_vehicle_tier_id: active.id
    };
    sessionStorage.setItem('last_search_payload', JSON.stringify(bookingPayload));
    const bookingResponse = Object.assign({}, searchResponse, { recommended_tier: active, optional_stops: {}, service_type: 'private_drop_off' });
    sessionStorage.setItem('last_search_response', JSON.stringify(bookingResponse));
    sessionStorage.setItem('airport_transfer_active_vehicle_tier_id', active.id);
    window.location.href = '/transportation/airport-transfer/booking';
  }

  document.addEventListener('DOMContentLoaded', function () {
    const button = byId('continue-booking');
    if (button) button.addEventListener('click', continueBooking);
    loadSearch();
  });
})();
