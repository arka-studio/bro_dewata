(function () {
  const RESTAURANT_STOP_FEE = 50000;
  const ROUNDING_UNIT = 50000;

  function formatCurrency(value) {
    if (value === null || value === undefined || value === "") {
      if (window.BroCurrency && typeof window.BroCurrency.skeleton === "function") {
        return window.BroCurrency.skeleton();
      }
      return `<span class="inline-block w-16 h-5 bg-slate-200 animate-pulse rounded"></span>`;
    }
    if (window.BroCurrency && typeof window.BroCurrency.format === "function") {
      return window.BroCurrency.format(value, null, 1.45);
    }
    return "IDR " + Math.round(value || 0).toLocaleString("en-US");
  }

  function roundUp(value) {
    return Math.ceil((value || 0) / ROUNDING_UNIT) * ROUNDING_UNIT;
  }

  function toNonNegativeInteger(value, fallback) {
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) return fallback;
    return Math.max(0, Math.trunc(parsed));
  }

  function getRequestedCapacity() {
    const payload = window.searchPayload || {};
    const paxInput = document.getElementById("form-adults");
    const luggageInput = document.getElementById("form-luggage");

    const adults = Math.max(
      1,
      toNonNegativeInteger(
        payload.adults !== undefined ? payload.adults : (paxInput ? paxInput.value : 1),
        1
      )
    );
    const luggage = toNonNegativeInteger(
      payload.luggage !== undefined ? payload.luggage : (luggageInput ? luggageInput.value : 0),
      0
    );

    return { adults, luggage };
  }

  function tierFitsRequest(tier) {
    if (!tier) return false;
    const request = getRequestedCapacity();
    const maxPax = toNonNegativeInteger(tier.max_pax, 0);
    const maxLuggage = toNonNegativeInteger(tier.max_luggage, 0);
    return maxPax >= request.adults && maxLuggage >= request.luggage;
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
    if (!window.searchResponse || !Array.isArray(window.searchResponse.vehicle_options)) return null;

    const options = window.searchResponse.vehicle_options;
    const active = options.find(v => v.id === window.activeVehicleTierId);
    if (active && tierFitsRequest(active)) return active;

    const recommended = window.searchResponse.recommended_tier;
    if (recommended && tierFitsRequest(recommended)) {
      return options.find(v => v.id === recommended.id) || recommended;
    }

    return options.find(tierFitsRequest) || active || recommended || options[0] || null;
  }

  function syncActiveTier(tier) {
    if (!tier || !tier.id) return;
    window.activeVehicleTierId = tier.id;
    const tierInput = document.getElementById("form-active-vehicle-tier-id");
    if (tierInput) tierInput.value = tier.id;
  }

  function getRecommendedTierId() {
    return window.searchResponse && window.searchResponse.recommended_tier
      ? window.searchResponse.recommended_tier.id
      : null;
  }

  function getTierBasePrice(tier) {
    if (!tier) return 0;
    const breakdown = tier.price_breakdown || {};
    return Number(breakdown.raw_price || breakdown.base_price || tier.price || 0);
  }

  function vehicleImageUrl(tier) {
    if (!tier || !tier.cover_url) return "";
    return String(tier.cover_url).startsWith("/") ? tier.cover_url : "/" + tier.cover_url;
  }

  function getMainVehicleBadge() {
    const card = document.getElementById("recommended-card");
    if (!card) return null;
    return document.getElementById("recommended-vehicle-badge")
      || card.querySelector(".bg-primary.text-on-primary")
      || card.firstElementChild;
  }

  function setMainVehicleBadge(chosenTier) {
    const badge = getMainVehicleBadge();
    if (!badge || !chosenTier) return;

    if (!tierFitsRequest(chosenTier)) {
      badge.textContent = "No vehicle fits your group";
      return;
    }

    const recommendedTierId = getRecommendedTierId();
    const firstFittingTier = window.searchResponse
      && Array.isArray(window.searchResponse.vehicle_options)
      ? window.searchResponse.vehicle_options.find(tierFitsRequest)
      : null;
    const effectiveRecommendedId = recommendedTierId || (firstFittingTier ? firstFittingTier.id : null);
    const isRecommended = effectiveRecommendedId && chosenTier.id === effectiveRecommendedId;
    badge.textContent = isRecommended ? "Recommended for your group" : "Selected vehicle";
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
    if (!chosenTier) return null;

    const selectedStopIds = getSelectedStopIds();
    const { selectedStops, stopFeeTotal } = calculatePaidStops(selectedStopIds);
    const basePrice = getTierBasePrice(chosenTier);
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

  window.updateVehicleDisplayVisuals = function updateVehicleDisplayVisualsPatched() {
    const chosenTier = getChosenTier();
    if (!chosenTier || !window.searchResponse) return;

    syncActiveTier(chosenTier);

    const title = document.getElementById("recommended-title");
    const image = document.getElementById("recommended-img");
    const pax = document.getElementById("recommended-pax");
    const luggage = document.getElementById("recommended-luggage");
    const price = document.getElementById("recommended-price");
    const mainButton = document.getElementById("btn-select-main-car");
    const fitsRequest = tierFitsRequest(chosenTier);

    setMainVehicleBadge(chosenTier);
    setTimeout(function () { setMainVehicleBadge(chosenTier); }, 50);
    setTimeout(function () { setMainVehicleBadge(chosenTier); }, 200);

    if (title) title.textContent = chosenTier.label || "Selected Vehicle";
    if (image) {
      image.src = vehicleImageUrl(chosenTier);
      image.alt = chosenTier.label || "Selected Vehicle";
    }
    if (pax) pax.textContent = "Max " + (chosenTier.max_pax || "-");
    if (luggage) luggage.textContent = (chosenTier.max_luggage || "-") + " bags";
    if (price) price.textContent = formatCurrency(getTierBasePrice(chosenTier));
    if (mainButton) {
      mainButton.textContent = fitsRequest ? "Selected car" : "Unavailable for this group";
      mainButton.disabled = true;
      mainButton.className = fitsRequest
        ? "w-full bg-primary text-on-primary font-label-md text-label-md py-3.5 rounded-full shadow-sm duration-100 transition-all font-bold uppercase tracking-wider opacity-90 cursor-default"
        : "w-full bg-surface-container-high text-on-surface-variant font-label-md text-label-md py-3.5 rounded-full duration-100 transition-all font-bold uppercase tracking-wider opacity-60 cursor-not-allowed";
    }

    renderVehicleSwitcher(chosenTier.id);

    if (typeof window.renderEstimatedTotalClientSide === "function") {
      window.renderEstimatedTotalClientSide();
    }
  };

  function renderVehicleSwitcher(activeTierId) {
    const altContainer = document.getElementById("alt-vehicles-list");
    if (!altContainer || !window.searchResponse || !Array.isArray(window.searchResponse.vehicle_options)) return;

    const request = getRequestedCapacity();
    altContainer.innerHTML = "";

    window.searchResponse.vehicle_options.forEach(function (tier) {
      const isActive = tier.id === activeTierId;
      if (isActive) return;

      const fitsRequest = tierFitsRequest(tier);
      const option = document.createElement("button");
      option.type = "button";
      option.disabled = !fitsRequest;
      option.setAttribute("aria-disabled", fitsRequest ? "false" : "true");

      if (fitsRequest) {
        option.className = "w-full text-left bg-surface-container-lowest rounded-xl border border-outline-variant/30 p-4 flex justify-between items-center hover:border-primary hover:shadow-sm cursor-pointer transition-all duration-300 active:scale-[0.99]";
        option.onclick = function () {
          window.selectVehicleTier(tier.id);
        };
      } else {
        option.className = "w-full text-left bg-surface-container-low rounded-xl border border-outline-variant/20 p-4 flex justify-between items-center cursor-not-allowed opacity-55";
      }

      option.innerHTML = `
        <div>
          <h4 class="font-label-md text-label-md text-on-surface font-extrabold">${tier.label}</h4>
          <p class="font-caption text-caption text-on-surface-variant font-medium">Max ${tier.max_pax} pax · ${tier.max_luggage} bags</p>
          <p class="font-caption text-caption ${fitsRequest ? "text-primary" : "text-error"} font-bold mt-1">
            ${fitsRequest ? "Tap to switch" : `Too small for ${request.adults} pax · ${request.luggage} bags`}
          </p>
        </div>
        <span class="font-label-md text-label-md font-black text-on-surface">${formatCurrency(getTierBasePrice(tier))}</span>
      `;
      altContainer.appendChild(option);
    });
  }

  window.selectVehicleTier = function selectVehicleTierPatched(tierId) {
    if (!window.searchResponse || !Array.isArray(window.searchResponse.vehicle_options)) return;
    const tier = window.searchResponse.vehicle_options.find(v => v.id === tierId);
    if (!tier || !tierFitsRequest(tier)) return;

    syncActiveTier(tier);

    setMainVehicleBadge(tier);
    window.updateVehicleDisplayVisuals();
    setTimeout(function () { setMainVehicleBadge(tier); }, 100);
    setTimeout(function () { setMainVehicleBadge(tier); }, 300);
  };

  window.renderEstimatedTotalClientSide = function renderEstimatedTotalClientSidePatched() {
    const container = document.getElementById("estimated-total-container");
    const estimate = window.calculateAirportTransferEstimate && window.calculateAirportTransferEstimate();
    if (!container || !estimate) return;

    const { chosenTier, selectedStops, basePrice, total } = estimate;
    const fitsRequest = tierFitsRequest(chosenTier);
    const request = getRequestedCapacity();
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

    const capacityWarning = fitsRequest
      ? ""
      : `
        <p class="font-caption text-caption text-error mb-4 bg-error-container p-3 rounded-xl border border-error/20 leading-relaxed font-bold">
          This vehicle cannot carry ${request.adults} passengers and ${request.luggage} bags. Edit the search or contact Bro Dewata.
        </p>
      `;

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
        ${capacityWarning}
        <p class="font-caption text-caption text-on-surface-variant mb-6 bg-surface-container-low p-3 rounded-xl border border-outline-variant/10 leading-relaxed font-medium">
          Note: Final price may be confirmed by Bro Dewata team via WhatsApp depending on selected stops and driver coordination.
        </p>
        <div class="space-y-3">
          <button
            onclick="handleContinueBooking()"
            ${fitsRequest ? "" : "disabled"}
            class="w-full ${fitsRequest ? "bg-primary text-on-primary hover:bg-green-dark shadow-sm active:scale-95" : "bg-surface-container-high text-on-surface-variant opacity-60 cursor-not-allowed"} font-label-md text-label-md py-3.5 rounded-full duration-100 transition-all font-bold uppercase tracking-wider">
            ${fitsRequest ? "Continue Booking" : "No suitable vehicle"}
          </button>
          <button onclick="handleWhatsappSupport()" class="w-full bg-surface-container-lowest border border-outline/30 text-on-surface font-label-md text-label-md py-3.5 rounded-full hover:bg-surface-container transition-all flex justify-center items-center gap-2 font-bold uppercase tracking-wider">
            <span class="material-symbols-outlined text-[18px]">chat</span>
            Contact via WhatsApp
          </button>
        </div>
      </div>
    `;
  };

  if (!window.__airportTransferCapacityGuardApplied && typeof window.handleContinueBooking === "function") {
    const originalContinueBooking = window.handleContinueBooking;
    window.handleContinueBooking = function () {
      const chosenTier = getChosenTier();
      if (!chosenTier || !tierFitsRequest(chosenTier)) {
        const request = getRequestedCapacity();
        window.alert(
          `No available vehicle can carry ${request.adults} passengers and ${request.luggage} bags. Please edit your search or contact Bro Dewata via WhatsApp.`
        );
        return;
      }

      syncActiveTier(chosenTier);
      return originalContinueBooking.apply(this, arguments);
    };
    window.__airportTransferCapacityGuardApplied = true;
  }

  if (!window.__airportTransferWhatsappEstimatePatchApplied && typeof window.handleWhatsappSupport === "function") {
    const originalWhatsappSupport = window.handleWhatsappSupport;
    window.handleWhatsappSupport = function () {
      const estimate = window.calculateAirportTransferEstimate && window.calculateAirportTransferEstimate();
      if (estimate && window.searchResponse) {
        window.searchResponse._computed_total_estimate = estimate.total;
      }
      return originalWhatsappSupport();
    };
    window.__airportTransferWhatsappEstimatePatchApplied = true;
  }

  if (window.searchResponse) {
    if (!window.activeVehicleTierId) {
      const recommended = window.searchResponse.recommended_tier;
      const firstFitting = Array.isArray(window.searchResponse.vehicle_options)
        ? window.searchResponse.vehicle_options.find(tierFitsRequest)
        : null;
      window.activeVehicleTierId = recommended && tierFitsRequest(recommended)
        ? recommended.id
        : (firstFitting ? firstFitting.id : null);
    }
    window.updateVehicleDisplayVisuals();
  }
})();
