(function () {
  const RESTAURANT_STOP_FEE = 50000;
  const ROUNDING_UNIT = 50000;
  let payload = null;
  let response = null;
  let selectedVehicle = null;
  let selectedStops = [];
  let estimate = null;

  function money(value) {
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

  function serviceType() {
    return String((payload && payload.service_type) || (response && response.service_type) || "airport_transfer");
  }

  function isDropOff() {
    return serviceType() === "private_drop_off";
  }

  function serviceLabel() {
    return isDropOff() ? "Private Drop Off" : "Airport Transfer";
  }

  function basePrice(tier) {
    const breakdown = (tier && tier.price_breakdown) || {};
    if (isDropOff()) return Number(breakdown.total || tier.price || breakdown.subtotal || breakdown.raw_price || breakdown.base_price || 0);
    return Number(breakdown.raw_price || breakdown.base_price || (tier && tier.price) || 0);
  }

  function transferTimeLabel() {
    if (isDropOff()) return "Pickup Time";
    const type = String((payload && payload.transfer_type) || "").toLowerCase();
    if (type.includes("depart")) return "Departure Time";
    return "Arrival Time";
  }

  function findStop(stopId) {
    const optionalStops = (response && response.optional_stops) || {};
    for (const cat in optionalStops) {
      const found = (optionalStops[cat] || []).find(function (item) {
        return item.place_id === stopId;
      });
      if (found) return found;
    }
    return null;
  }

  function initState() {
    const rawPayload = sessionStorage.getItem("last_search_payload");
    const rawResponse = sessionStorage.getItem("last_search_response");
    if (!rawPayload || !rawResponse) return false;

    payload = JSON.parse(rawPayload);
    response = JSON.parse(rawResponse);

    const activeTierId = sessionStorage.getItem("airport_transfer_active_vehicle_tier_id")
      || payload.active_vehicle_tier_id
      || (response.recommended_tier && response.recommended_tier.id);

    selectedVehicle = (response.vehicle_options || []).find(function (v) {
      return v.id === activeTierId;
    }) || response.recommended_tier || (response.vehicle_options || [])[0];

    const stopIds = payload.selected_stop_place_ids || [];
    selectedStops = stopIds.map(findStop).filter(Boolean);

    const stopFeeTotal = selectedStops.reduce(function (sum, stop) {
      return sum + (String(stop.category || "").toLowerCase() === "restaurant" ? RESTAURANT_STOP_FEE : 0);
    }, 0);

    estimate = {
      base: basePrice(selectedVehicle),
      stopFeeTotal: isDropOff() ? 0 : stopFeeTotal,
      total: roundUp(basePrice(selectedVehicle) + (isDropOff() ? 0 : stopFeeTotal))
    };

    return true;
  }

  function applyServiceUI() {
    document.title = serviceLabel() + " Booking Details - Bro Dewata";
    const label = document.getElementById("booking-service-label");
    const title = document.getElementById("booking-page-title");
    const subtitle = document.getElementById("booking-page-subtitle");
    const flightCard = document.getElementById("flight-details-card");
    const operationalTitle = document.getElementById("operational-details-title");
    const hotelLabel = document.getElementById("hotel-building-label");
    const meetingLabel = document.getElementById("meeting-point-label");
    const nameSignField = document.getElementById("name-sign-field");
    const submitButton = document.getElementById("submit-booking");

    if (label) label.textContent = serviceLabel();
    if (title) title.textContent = "Complete your " + serviceLabel().toLowerCase() + " booking";
    if (subtitle) subtitle.textContent = isDropOff()
      ? "Your pickup, destination, date, time, vehicle, and total are already filled from the previous step."
      : "Your route, destination, date, time, vehicle, stops, and total are already filled from the previous step.";
    if (submitButton) submitButton.textContent = "Pay Now";

    if (flightCard) flightCard.classList.toggle("hidden", isDropOff());
    if (operationalTitle) operationalTitle.textContent = isDropOff() ? "Pickup / Drop-off Details" : "Pickup / Drop-off Details";
    if (hotelLabel) hotelLabel.textContent = isDropOff() ? "Pickup Detail / Location Note" : "Hotel / Villa / Building";
    if (meetingLabel) meetingLabel.textContent = isDropOff() ? "Drop-off Detail / Location Note" : "Room / Lobby / Meeting Point";
    if (nameSignField) nameSignField.classList.toggle("hidden", isDropOff());
  }

  function renderSummary() {
    applyServiceUI();

    const flightSummary = document.getElementById("flight-time-summary");
    if (flightSummary && !isDropOff()) {
      flightSummary.innerHTML = `<span class="font-bold text-gray-800">${transferTimeLabel()}:</span> ${payload.time || "-"}. Flight number and airline are optional.`;
    }

    const route = response.route || {};
    const pickupName = route.pickup && route.pickup.name || payload.pickup_name || "Pickup";
    const destinationName = route.destination && route.destination.name || payload.destination_name || "Destination";
    const distanceHTML = isDropOff() && route.distance_text ? `<div><p class="text-gray-500 font-bold uppercase text-xs">Distance</p><p class="font-bold">${route.distance_text}</p></div>` : "";
    const durationHTML = isDropOff() && route.duration_text ? `<div><p class="text-gray-500 font-bold uppercase text-xs">Duration</p><p class="font-bold">${route.duration_text}</p></div>` : "";
    const stopsHTML = isDropOff() ? "" : `<div><p class="text-gray-500 font-bold uppercase text-xs">Stops</p><p class="font-bold">${selectedStops.length ? selectedStops.map(s => s.name).join(", ") : "No extra stop"}</p></div>`;

    document.getElementById("summary-content").innerHTML = `
      <div><p class="text-gray-500 font-bold uppercase text-xs">Service</p><p class="font-bold">${serviceLabel()}</p></div>
      <div><p class="text-gray-500 font-bold uppercase text-xs">Pickup</p><p class="font-bold">${pickupName}</p></div>
      <div><p class="text-gray-500 font-bold uppercase text-xs">Destination</p><p class="font-bold">${destinationName}</p></div>
      <div class="grid grid-cols-2 gap-3"><div><p class="text-gray-500 font-bold uppercase text-xs">Date</p><p class="font-bold">${payload.date || "-"}</p></div><div><p class="text-gray-500 font-bold uppercase text-xs">${transferTimeLabel()}</p><p class="font-bold">${payload.time || "-"}</p></div></div>
      <div class="grid grid-cols-2 gap-3"><div><p class="text-gray-500 font-bold uppercase text-xs">Passengers</p><p class="font-bold">${payload.adults || 1} adults</p></div><div><p class="text-gray-500 font-bold uppercase text-xs">Luggage</p><p class="font-bold">${payload.luggage || 0} bags</p></div></div>
      <div><p class="text-gray-500 font-bold uppercase text-xs">Vehicle</p><p class="font-bold">${selectedVehicle.label}</p></div>
      ${distanceHTML}
      ${durationHTML}
      ${stopsHTML}
    `;

    const stopsPrice = isDropOff() ? "" : selectedStops.map(function (stop) {
      const fee = String(stop.category || "").toLowerCase() === "restaurant" ? RESTAURANT_STOP_FEE : 0;
      const feeAttr = fee ? `data-price-idr="${fee}"` : "";
      return `<div class="flex justify-between gap-4 text-gray-600"><span>Extra Stop (${stop.name})</span><span ${feeAttr} class="${fee ? 'font-bold text-gray-900' : 'font-bold text-green-700'} whitespace-nowrap">${fee ? '+' + money(fee) : 'Free Stop'}</span></div>`;
    }).join("");

    document.getElementById("price-content").innerHTML = `
      <div class="flex justify-between gap-4 text-gray-600"><span>Base Transfer (${selectedVehicle.label})</span><span data-price-idr="${estimate.base}" data-service-type="airport_transfer" class="font-bold text-gray-900 whitespace-nowrap">${money(estimate.base)}</span></div>
      ${stopsPrice}
      <div class="pt-3 border-t flex justify-between gap-4 text-lg font-extrabold"><span>Total Estimate</span><span data-price-idr="${estimate.total}" data-service-type="airport_transfer" class="text-green-700 whitespace-nowrap">${money(estimate.total)}</span></div>
    `;

    // Trigger currency helper re-scan to immediately apply converted currency
    if (window.BroCurrency && typeof window.BroCurrency.init === "function") {
      try {
        const currentData = window.BroCurrency.getData();
        if (currentData && currentData.currency) {
          const priceEls = document.querySelectorAll("#price-content [data-price-idr]");
          priceEls.forEach(el => {
            const idrVal = el.dataset.priceIdr;
            if (idrVal) {
              el.textContent = window.BroCurrency.format(idrVal, currentData.currency, 1.45);
            }
          });
        }
      } catch (err) {
        console.warn("[AirportTransferBooking] Currency refresh error:", err);
      }
    }
  }

  function syncFullWhatsappNumber() {
    const codeSelect = document.getElementById("country-code-select");
    const numberInput = document.getElementById("whatsapp-number-input");
    const hiddenInput = document.getElementById("whatsapp-full-input");
    if (!codeSelect || !numberInput) return "";

    const code = codeSelect.value || "+62";
    let rawDigits = numberInput.value.trim().replace(/\D/g, "");
    if (rawDigits.startsWith("0")) {
      rawDigits = rawDigits.substring(1);
    }
    const full = rawDigits ? (code + rawDigits) : "";
    if (hiddenInput) hiddenInput.value = full;
    return full;
  }

  function cleanAndParsePhoneNumber() {
    const codeSelect = document.getElementById("country-code-select");
    const numberInput = document.getElementById("whatsapp-number-input");
    if (!codeSelect || !numberInput) return;

    let rawVal = numberInput.value.trim();
    if (!rawVal) return;

    const dialCodes = Array.from(codeSelect.options).map(o => o.value).sort((a, b) => b.length - a.length);

    let matchedCode = null;
    let digitsOnly = rawVal.replace(/\D/g, "");
    let remainingDigits = digitsOnly;

    if (rawVal.startsWith("+")) {
      const compactVal = rawVal.replace(/\s+/g, "");
      matchedCode = dialCodes.find(code => compactVal.startsWith(code));
      if (matchedCode) {
        const codeDigits = matchedCode.replace(/\D/g, "");
        remainingDigits = digitsOnly.slice(codeDigits.length);
      }
    } else {
      const matchedWithNoPlus = dialCodes.find(code => {
        const codeDigits = code.replace(/\D/g, "");
        return digitsOnly.startsWith(codeDigits) && digitsOnly.length > codeDigits.length + 3;
      });
      if (matchedWithNoPlus) {
        matchedCode = matchedWithNoPlus;
        const codeDigits = matchedWithNoPlus.replace(/\D/g, "");
        remainingDigits = digitsOnly.slice(codeDigits.length);
      }
    }

    if (matchedCode) {
      codeSelect.value = matchedCode;
    }

    remainingDigits = remainingDigits.replace(/^0+/, "");
    if (numberInput.value !== remainingDigits) {
      numberInput.value = remainingDigits;
    }
  }

  function initWhatsappInput() {
    const codeSelect = document.getElementById("country-code-select");
    const numberInput = document.getElementById("whatsapp-number-input");
    if (!codeSelect || !numberInput) return;

    cleanAndParsePhoneNumber();

    codeSelect.addEventListener("change", function() {
      syncFullWhatsappNumber();
    });
    numberInput.addEventListener("input", function() {
      cleanAndParsePhoneNumber();
      syncFullWhatsappNumber();
    });
    numberInput.addEventListener("blur", function() {
      cleanAndParsePhoneNumber();
      syncFullWhatsappNumber();
    });
    numberInput.addEventListener("paste", function() {
      setTimeout(function() {
        cleanAndParsePhoneNumber();
        syncFullWhatsappNumber();
      }, 0);
    });

    syncFullWhatsappNumber();
  }

  let flightDebounceTimer = null;

  async function verifyAndPrefillFlight() {
    const flightInput = document.querySelector('input[name="flight_number"]');
    const airlineInput = document.querySelector('input[name="airline"]');
    const flightBadge = document.getElementById('flight-status-badge');
    if (!flightInput) return;

    const val = flightInput.value.trim();
    if (!val || val.length < 3) {
      if (flightBadge) {
        flightBadge.classList.add("hidden");
        flightBadge.innerHTML = "";
      }
      return;
    }

    if (flightBadge) {
      flightBadge.className = "mt-3 p-3 rounded-xl text-xs font-semibold flex items-center gap-2 bg-gray-100 text-gray-700";
      flightBadge.innerHTML = '<span class="animate-spin h-3.5 w-3.5 border-2 border-gray-500 border-t-transparent rounded-full"></span> Checking flight schedule...';
      flightBadge.classList.remove("hidden");
    }

    try {
      const pDateVal = (payload && payload.date) || "";
      const res = await fetch(`/api/flights/verify?flight_number=${encodeURIComponent(val)}&date=${encodeURIComponent(pDateVal)}`);
      const data = await res.json();

      if (data.ok && data.verified) {
        if (airlineInput && data.airline) {
          airlineInput.value = data.airline;
        }
        if (flightBadge) {
          flightBadge.className = "mt-3 p-3 rounded-xl text-xs font-semibold flex flex-col gap-1 bg-green-50 border border-green-200 text-green-800";
          let statusText = (data.flight_status || "scheduled").toUpperCase();
          let delayText = data.delay_minutes > 0 ? ` • Delayed ${data.delay_minutes}m` : " • On Time";
          flightBadge.innerHTML = `
            <div class="font-extrabold flex items-center gap-1">
              <span class="material-symbols-outlined text-sm text-green-700">flight_land</span>
              ${data.airline} ${data.flight_iata} (${data.departure_airport || 'Origin'} → ${data.arrival_airport || 'DPS'})
            </div>
            <div class="text-[11px] text-green-700">
              Status: <span class="font-bold">${statusText}</span>${delayText}
            </div>
          `;
        }
      } else if (data.ok && data.not_found) {
        if (flightBadge) {
          flightBadge.className = "mt-3 p-2.5 rounded-xl text-xs font-medium bg-amber-50 border border-amber-200 text-amber-800";
          flightBadge.innerHTML = `⚠️ Flight ${data.flight_iata || val.toUpperCase()} not found in schedule for ${pDateVal || 'selected date'}. Flight recorded for airport delivery.`;
        }
      } else if (data.ok) {
        if (flightBadge) {
          flightBadge.className = "mt-3 p-2.5 rounded-xl text-xs font-medium bg-blue-50 border border-blue-200 text-blue-800";
          flightBadge.innerHTML = `✓ Flight ${data.flight_iata || val.toUpperCase()} recorded for airport delivery.`;
        }
      } else {
        if (flightBadge) {
          flightBadge.className = "mt-3 p-2.5 rounded-xl text-xs font-medium bg-red-50 border border-red-200 text-red-800";
          flightBadge.innerHTML = data.message || `Flight ${val.toUpperCase()} recorded.`;
        }
      }
    } catch (err) {
      console.error("[Flight Booking JS] Error verifying flight:", err);
      if (flightBadge) flightBadge.classList.add("hidden");
    }
  }

  function initFlightPrefill() {
    const flightInput = document.querySelector('input[name="flight_number"]');
    if (!flightInput || isDropOff()) return;

    if (payload && payload.flight_number && !flightInput.value) {
      flightInput.value = payload.flight_number;
    }

    flightInput.addEventListener("input", function() {
      clearTimeout(flightDebounceTimer);
      flightDebounceTimer = setTimeout(verifyAndPrefillFlight, 600);
    });

    if (flightInput.value) {
      verifyAndPrefillFlight();
    }
  }

  function formObject() {
    syncFullWhatsappNumber();
    const form = document.getElementById("booking-form");
    const data = new FormData(form);
    const flightTimeKey = String(payload.transfer_type || "").toLowerCase().includes("depart") ? "departure_time" : "arrival_time";
    const flight = { flight_number: "", airline: "", arrival_time: "", departure_time: "" };
    if (!isDropOff()) {
      flight.flight_number = data.get("flight_number");
      flight.airline = data.get("airline");
      flight[flightTimeKey] = payload.time || "";
    }

    const existingNotes = payload.notes || "";
    const formNotes = data.get("notes") || "";
    const notes = [existingNotes, formNotes].filter(Boolean).join("\n");

    return {
      service_type: serviceType(),
      customer: {
        full_name: data.get("full_name"),
        whatsapp: data.get("whatsapp") || data.get("whatsapp_local"),
        email: data.get("email"),
        country: data.get("country")
      },
      flight: flight,
      operational_details: {
        hotel_or_building: data.get("hotel_or_building"),
        meeting_point: data.get("meeting_point"),
        name_sign: isDropOff() ? "" : data.get("name_sign"),
        pickup_detail: data.get("hotel_or_building"),
        dropoff_detail: data.get("meeting_point")
      },
      assistance: {
        baby_seat: data.get("baby_seat") === "on",
        elderly_passenger: data.get("elderly_passenger") === "on",
        wheelchair: data.get("wheelchair") === "on",
        extra_luggage: data.get("extra_luggage") === "on"
      },
      notes: notes,
      request_details: {
        ...payload,
        service_type: serviceType(),
        children: Number(data.get("children") || 0),
        selected_stop_place_ids: selectedStops.map(s => s.place_id),
        active_vehicle_tier_id: selectedVehicle.id
      },
      route: response.route,
      selected_vehicle: selectedVehicle,
      selected_stops: isDropOff() ? [] : selectedStops,
      pricing: {
        currency: "IDR",
        base_price: estimate.base,
        extra_stop_total: estimate.stopFeeTotal,
        total_estimate: estimate.total,
        pricing_source: isDropOff() ? "private_drop_off_result" : "airport_transfer_result",
        is_estimate: true
      }
    };
  }

  async function submitBooking() {
    const form = document.getElementById("booking-form");
    if (!form.reportValidity()) return;

    const button = document.getElementById("submit-booking");
    const status = document.getElementById("submit-status");
    button.disabled = true;
    button.textContent = "Creating booking...";
    status.textContent = "Saving your booking before payment method selection...";

    try {
      const res = await fetch("/api/airport-transfer/bookings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(formObject())
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || "Failed to create booking");
      sessionStorage.setItem("last_transport_booking_code", data.booking_code);
      if (data.payment_code) sessionStorage.setItem("last_transport_payment_code", data.payment_code);
      if (data.whatsapp_url) sessionStorage.setItem("last_transport_whatsapp_url", data.whatsapp_url);

      const payUrl = data.payment_method_url || data.payment_redirect_url || data.payment_status_url;
      if (payUrl) {
        status.textContent = "Booking created: " + data.booking_code + ". Opening payment method page...";
        window.location.href = payUrl;
        return;
      }

      status.innerHTML = `Booking created: <strong>${data.booking_code}</strong>. Payment page is not ready yet. <a class="font-bold text-green-700 underline" href="${data.whatsapp_url || '/'}">Contact via WhatsApp</a>.`;
      button.disabled = false;
      button.textContent = "Pay Now";
    } catch (err) {
      status.textContent = err.message || "Something went wrong.";
      button.disabled = false;
      button.textContent = "Pay Now";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    if (!initState()) {
      const empty = document.getElementById("empty-state");
      const emptyLink = document.getElementById("empty-state-link");
      if (emptyLink) emptyLink.href = "/transportation";
      empty.classList.remove("hidden");
      return;
    }
    document.getElementById("booking-page").classList.remove("hidden");
    renderSummary();
    initWhatsappInput();
    initFlightPrefill();
    document.getElementById("submit-booking").addEventListener("click", submitBooking);
  });
})();
