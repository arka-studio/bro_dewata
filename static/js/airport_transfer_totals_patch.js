(function () {
  const RESTAURANT_STOP_FEE = 50000;
  const ROUNDING_UNIT = 50000;

  function formatCurrency(value) {
    return "IDR " + Math.round(value || 0).toLocaleString("en-US");
  }

  function roundUp(value) {
    return Math.ceil((value || 0) / ROUNDING_UNIT) * ROUNDING_UNIT;
  }

  function getSelectedStopIds() {
    const input = document.getElementById("form-selected-stop-place-ids");
    return input && input.value ? input.value.split(",").map(s => s.trim()).filter(Boolean) : [];
  }

  function findStopById(stopId) {
    const optionalStops = (window.searchResponse && window.searchResponse.optional_stops) || {};
    for (const category in optionalStops) {
      const stops = optionalStops[category] || [];
      const found = stops.find(item => item.place_id === stopId);
      if (found) return found;
    }
    return null;
  }

  function getChosenTier() {
    if (!window.searchResponse || !window.searchResponse.vehicle_options) return null;
    return window.searchResponse.vehicle_options.find(v => v.id === window.activeVehicleTierId) || window.searchResponse.vehicle_options[0];
  }

  function calculatePaidStops(selectedStopIds) {
    const selectedStops = [];
    let stopFeeTotal = 0;

    selectedStopIds.forEach(stopId => {
      const stop = findStopById(stopId);
      if (!stop) return;
      const category = String(stop.category || "").toLowerCase();
      const isPaid = category === "restaurant";
      const fee = isPaid ? RESTAURANT_STOP_FEE : 0;
      stop._computed_stop_fee = fee;
      selectedStops.push(stop);
      stopFeeTotal += fee;
    });

    return { selectedStops, stopFeeTotal };
  }

  window.calculateAirportTransferEstimate = function () {
    const chosenTier = getChosenTier();
    if (!chosenTier || !chosenTier.price_breakdown) return null;

    const selectedStopIds = getSelectedStopIds();
    const { selectedStops, stopFeeTotal } = calculatePaidStops(selectedStopIds);
    const basePrice = Number(chosenTier.price_breakdown.raw_price || chosenTier.price_breakdown.base_price || chosenTier.price || 0);
    const total = roundUp(basePrice + stopFeeTotal);

    return {
      chosenTier,
      selectedStopIds,
      selectedStops,
      basePrice,
      stopFeeTotal,
      total,
    };
  };

  window.renderEstimatedTotalClientSide = function renderEstimatedTotalClientSidePatched() {
    const container = document.getElementById("estimated-total-container");
    const estimate = window.calculateAirportTransferEstimate && window.calculateAirportTransferEstimate();
    if (!container || !estimate) return;

    const { chosenTier, selectedStops, basePrice, total } = estimate;
    let stopsHTML = "";

    selectedStops.forEach(stop => {
      const fee = Number(stop._computed_stop_fee || 0);
      const feeText = fee > 0 ? "+" + formatCurrency(fee) : "Free Stop";
      const feeClass = fee > 0 ? "font-bold" : "text-primary font-bold";
      stopsHTML += `
        <div class="flex justify-between font-body-md text-body-md text-on-surface-variant">
          <span>Extra Stop (${stop.name})</span>
          <span class="${feeClass}">${feeText}</span>
        </div>
      `;
    });

    container.innerHTML = `
      <div class="bg-surface-container-lowest rounded-2xl border border-outline-variant/30 p-6 shadow-ambient">
        <h3 class="font-headline-md text-headline-md text-on-surface mb-4 font-extrabold tracking-tight">Estimated Total</h3>
        <div class="space-y-3 mb-6">
          <div class="flex justify-between font-body-md text-body-md text-on-surface-variant">
            <span id="recap-vehicle-label">Base Transfer (${chosenTier.label})</span>
            <span id="recap-base-price" class="font-bold">${formatCurrency(basePrice)}</span>
          </div>
          ${stopsHTML}
          <div class="pt-3 border-t border-outline-variant/20 flex justify-between font-headline-md text-headline-md font-bold text-on-surface">
            <span>Total Estimate</span>
            <span id="recap-total-price" class="font-extrabold text-primary">${formatCurrency(total)}</span>
          </div>
        </div>
        <p class="font-caption text-caption text-on-surface-variant mb-6 bg-surface-container-low p-3 rounded-xl border border-outline-variant/10 leading-relaxed font-medium">
          Note: Final price may be confirmed by Bro Dewata team via WhatsApp depending on selected stops and driver coordination.
        </p>
        <div class="space-y-3">
          <button onclick="handleContinueBooking()" class="w-full bg-primary text-on-primary font-label-md text-label-md py-3.5 rounded-full hover:bg-green-dark shadow-sm active:scale-95 duration-100 transition-all font-bold uppercase tracking-wider">
            Continue Booking
          </button>
          <button onclick="handleWhatsappSupport()" class="w-full bg-surface-container-lowest border border-outline/30 text-on-surface font-label-md text-label-md py-3.5 rounded-full hover:bg-surface-container transition-all flex justify-center items-center gap-2 font-bold uppercase tracking-wider">
            <span class="material-symbols-outlined text-[18px]">chat</span>
            Contact via WhatsApp
          </button>
        </div>
      </div>
    `;
  };

  if (!window.__airportTransferTotalsSelectPatchApplied && typeof window.selectVehicleTier === "function") {
    const originalSelectVehicleTier = window.selectVehicleTier;
    window.selectVehicleTier = function (tierId) {
      originalSelectVehicleTier(tierId);
      if (typeof window.renderEstimatedTotalClientSide === "function") {
        window.renderEstimatedTotalClientSide();
      }
    };
    window.__airportTransferTotalsSelectPatchApplied = true;
  }

  if (!window.__airportTransferTotalsWhatsappPatchApplied && typeof window.handleWhatsappSupport === "function") {
    const originalWhatsappSupport = window.handleWhatsappSupport;
    window.handleWhatsappSupport = function () {
      const estimate = window.calculateAirportTransferEstimate && window.calculateAirportTransferEstimate();
      if (estimate && window.searchResponse) {
        window.searchResponse._computed_total_estimate = estimate.total;
      }
      return originalWhatsappSupport();
    };
    window.__airportTransferTotalsWhatsappPatchApplied = true;
  }

  if (typeof window.renderEstimatedTotalClientSide === "function") {
    window.renderEstimatedTotalClientSide();
  }
})();
