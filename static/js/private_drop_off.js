(function () {
  function byId(id) { return document.getElementById(id); }

  const state = { pickup: null, destination: null };

  function showLocationError() { const error = byId('location-error'); if (error) error.classList.remove('hidden'); }
  function hideLocationError() { const error = byId('location-error'); if (error) error.classList.add('hidden'); }

  function isValidBaliPlace(place) {
    if (!place) return false;
    const formattedAddress = (place.formatted_address || '').toLowerCase();
    if (formattedAddress.includes('bali')) return true;
    const components = place.address_components || [];
    for (let i = 0; i < components.length; i++) {
      const types = components[i].types || [];
      if (types.includes('administrative_area_level_1')) {
        const name = (components[i].long_name || '').toLowerCase();
        const shortName = (components[i].short_name || '').toLowerCase();
        if (name.includes('bali') || shortName.includes('bali')) return true;
      }
    }
    return false;
  }

  function savePlace(prefix, place) {
    const location = place.geometry && place.geometry.location;
    const lat = location ? location.lat() : '';
    const lng = location ? location.lng() : '';
    byId(prefix + '_place_id').value = place.place_id || '';
    byId(prefix + '_name').value = place.name || place.formatted_address || '';
    byId(prefix + '_lat').value = lat;
    byId(prefix + '_lng').value = lng;
    return { place_id: place.place_id || '', name: place.name || place.formatted_address || '', formatted_address: place.formatted_address || '', lat: lat, lng: lng };
  }

  function clearPlace(prefix) {
    byId(prefix + '_place_id').value = '';
    byId(prefix + '_name').value = '';
    byId(prefix + '_lat').value = '';
    byId(prefix + '_lng').value = '';
    state[prefix] = null;
  }

  window.initPrivateDropOffAutocomplete = function () {
    if (typeof google === 'undefined' || !google.maps || !google.maps.places) {
      console.warn('Google Places API is not available for Private Drop Off.');
      return;
    }
    const pickupInput = byId('pickup-input');
    const destinationInput = byId('destination-input');
    if (!pickupInput || !destinationInput) return;
    const baliBounds = new google.maps.LatLngBounds(new google.maps.LatLng(-8.90, 114.40), new google.maps.LatLng(-8.00, 115.75));
    const options = { bounds: baliBounds, strictBounds: true, componentRestrictions: { country: 'id' }, fields: ['place_id', 'name', 'formatted_address', 'geometry', 'address_components'], types: ['geocode', 'establishment'] };
    const pickupAutocomplete = new google.maps.places.Autocomplete(pickupInput, options);
    const destinationAutocomplete = new google.maps.places.Autocomplete(destinationInput, options);

    pickupAutocomplete.addListener('place_changed', function () {
      hideLocationError();
      const place = pickupAutocomplete.getPlace();
      if (!place || !place.geometry || !isValidBaliPlace(place)) { clearPlace('pickup'); pickupInput.value = ''; showLocationError(); return; }
      state.pickup = savePlace('pickup', place);
    });

    destinationAutocomplete.addListener('place_changed', function () {
      hideLocationError();
      const place = destinationAutocomplete.getPlace();
      if (!place || !place.geometry || !isValidBaliPlace(place)) { clearPlace('destination'); destinationInput.value = ''; showLocationError(); return; }
      state.destination = savePlace('destination', place);
    });

    pickupInput.addEventListener('input', function () { hideLocationError(); clearPlace('pickup'); });
    destinationInput.addEventListener('input', function () { hideLocationError(); clearPlace('destination'); });
  };

  document.addEventListener('DOMContentLoaded', function () {
    const mobileToggle = byId('mobile-toggle');
    const mobileMenu = byId('mobile-menu');
    if (mobileToggle && mobileMenu) {
      mobileToggle.addEventListener('click', function () { mobileMenu.classList.toggle('open'); });
    }
    const cta = byId('cta-get-price');
    const widget = byId('dropoff-widget');
    if (cta && widget) {
      cta.addEventListener('click', function () { widget.scrollIntoView({ behavior: 'smooth', block: 'start' }); });
    }
    const today = new Date().toISOString().split('T')[0];
    const dateInput = byId('date');
    if (dateInput) dateInput.min = today;
    const form = byId('dropoff-form');
    if (!form) return;
    const adultsInput = byId('adults');
    const luggageInput = byId('luggage');
    const adultsLabel = byId('adults-label');
    const luggageLabel = byId('luggage-label');
    const adultsSub = byId('adults-sub');
    const adultsAdd = byId('adults-add');
    const luggageSub = byId('luggage-sub');
    const luggageAdd = byId('luggage-add');
    const MAX_ADULTS = 10;

    function setButtonState(button, disabled) {
      button.disabled = disabled;
      button.classList.toggle('opacity-40', disabled);
      button.classList.toggle('cursor-not-allowed', disabled);
    }

    function syncPassengerLuggageLimits() {
      const adults = Math.min(MAX_ADULTS, Math.max(1, Math.trunc(Number(adultsInput.value) || 1)));
      const luggage = Math.min(adults, Math.max(0, Math.trunc(Number(luggageInput.value) || 0)));
      adultsInput.value = String(adults);
      luggageInput.value = String(luggage);
      adultsLabel.textContent = String(adults);
      luggageLabel.textContent = String(luggage);
      setButtonState(adultsSub, adults <= 1);
      setButtonState(adultsAdd, adults >= MAX_ADULTS);
      setButtonState(luggageSub, luggage <= 0);
      setButtonState(luggageAdd, luggage >= adults);
    }

    adultsSub.addEventListener('click', function () {
      adultsInput.value = String(Number(adultsInput.value) - 1);
      syncPassengerLuggageLimits();
    });
    adultsAdd.addEventListener('click', function () {
      adultsInput.value = String(Number(adultsInput.value) + 1);
      syncPassengerLuggageLimits();
    });
    luggageSub.addEventListener('click', function () {
      luggageInput.value = String(Number(luggageInput.value) - 1);
      syncPassengerLuggageLimits();
    });
    luggageAdd.addEventListener('click', function () {
      luggageInput.value = String(Number(luggageInput.value) + 1);
      syncPassengerLuggageLimits();
    });
    syncPassengerLuggageLimits();

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      syncPassengerLuggageLimits();
      hideLocationError();
      if (!byId('pickup_place_id').value || !byId('destination_place_id').value) {
        showLocationError();
        if (!byId('pickup_place_id').value) byId('pickup-input').focus(); else byId('destination-input').focus();
        return;
      }
      const payload = {
        service_type: 'private_drop_off',
        pickup_place_id: byId('pickup_place_id').value,
        pickup_name: byId('pickup_name').value || byId('pickup-input').value,
        pickup_lat: byId('pickup_lat').value,
        pickup_lng: byId('pickup_lng').value,
        destination_place_id: byId('destination_place_id').value,
        destination_name: byId('destination_name').value || byId('destination-input').value,
        destination_lat: byId('destination_lat').value,
        destination_lng: byId('destination_lng').value,
        date: byId('date').value,
        time: byId('time').value,
        adults: Number(byId('adults').value || 1),
        luggage: Number(byId('luggage').value || 0),
        notes: byId('notes').value || ''
      };
      sessionStorage.setItem('private_drop_off_payload', JSON.stringify(payload));
      window.location.href = '/transportation/private-drop-off/result';
    });
  });
})();
