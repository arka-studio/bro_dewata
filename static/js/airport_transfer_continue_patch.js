(function () {
  function readJson(key, fallback) {
    try {
      var raw = sessionStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (error) {
      console.error('[Bro Dewata] Failed to parse sessionStorage key:', key, error);
      return fallback;
    }
  }

  function getSelectedStopIds() {
    var input = document.getElementById('form-selected-stop-place-ids');
    if (!input || !input.value) return [];
    return input.value.split(',').map(function (value) { return value.trim(); }).filter(Boolean);
  }

  function getActiveTierId(payload, response) {
    return window.activeVehicleTierId
      || (document.getElementById('form-active-vehicle-tier-id') || {}).value
      || (payload && payload.active_vehicle_tier_id)
      || (response && response.recommended_tier && response.recommended_tier.id)
      || (response && Array.isArray(response.vehicle_options) && response.vehicle_options[0] && response.vehicle_options[0].id)
      || '';
  }

  function normalizeSearchPayload(payload, response) {
    var nextPayload = payload || {};
    nextPayload.service_type = nextPayload.service_type || 'airport_transfer';
    nextPayload.selected_stop_place_ids = getSelectedStopIds();
    nextPayload.active_vehicle_tier_id = getActiveTierId(nextPayload, response);
    return nextPayload;
  }

  function syncAirportTransferPayload() {
    var payload = readJson('last_search_payload', {});
    var response = window.searchResponse || readJson('last_search_response', null);
    var nextPayload = normalizeSearchPayload(payload, response);

    sessionStorage.setItem('last_search_payload', JSON.stringify(nextPayload));
    if (response) {
      sessionStorage.setItem('last_search_response', JSON.stringify(response));
    }
    if (nextPayload.active_vehicle_tier_id) {
      sessionStorage.setItem('airport_transfer_active_vehicle_tier_id', nextPayload.active_vehicle_tier_id);
    }
    return nextPayload;
  }

  window.bdAirportTransferSyncPayload = syncAirportTransferPayload;

  window.handleContinueBooking = function () {
    var payload = syncAirportTransferPayload();
    if (!payload.pickup_place_id || !payload.destination_place_id || !payload.date || !payload.time) {
      alert('Please complete route, date, and time before continuing to booking.');
      return;
    }
    window.location.assign('/transportation/airport-transfer/booking');
  };
})();
