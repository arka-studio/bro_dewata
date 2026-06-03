(function () {
  const RESTAURANT_STOP_FEE = 50000;
  const ROUNDING_UNIT = 50000;
  let payload = null;
  let response = null;
  let selectedVehicle = null;
  let selectedStops = [];
  let estimate = null;

  function money(value) {
    return "IDR " + Math.round(value || 0).toLocaleString("en-US");
  }

  function roundUp(value) {
    return Math.ceil((value || 0) / ROUNDING_UNIT) * ROUNDING_UNIT;
  }

  function basePrice(tier) {
    const breakdown = (tier && tier.price_breakdown) || {};
    return Number(breakdown.raw_price || breakdown.base_price || (tier && tier.price) || 0);
  }

  function transferTimeLabel() {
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
      stopFeeTotal: stopFeeTotal,
      total: roundUp(basePrice(selectedVehicle) + stopFeeTotal)
    };

    return true;
  }

  function renderSummary() {
    const flightSummary = document.getElementById("flight-time-summary");
    if (flightSummary) {
      flightSummary.innerHTML = `<span class="font-bold text-gray-800">${transferTimeLabel()}:</span> ${payload.time || "-"}. Flight number and airline are optional.`;
    }

    document.getElementById("summary-content").innerHTML = `
      <div><p class="text-gray-500 font-bold uppercase text-xs">Pickup</p><p class="font-bold">${response.route.pickup.name}</p></div>
      <div><p class="text-gray-500 font-bold uppercase text-xs">Destination</p><p class="font-bold">${response.route.destination.name}</p></div>
      <div class="grid grid-cols-2 gap-3"><div><p class="text-gray-500 font-bold uppercase text-xs">Date</p><p class="font-bold">${payload.date}</p></div><div><p class="text-gray-500 font-bold uppercase text-xs">${transferTimeLabel()}</p><p class="font-bold">${payload.time}</p></div></div>
      <div class="grid grid-cols-2 gap-3"><div><p class="text-gray-500 font-bold uppercase text-xs">Passengers</p><p class="font-bold">${payload.adults} adults</p></div><div><p class="text-gray-500 font-bold uppercase text-xs">Luggage</p><p class="font-bold">${payload.luggage} bags</p></div></div>
      <div><p class="text-gray-500 font-bold uppercase text-xs">Vehicle</p><p class="font-bold">${selectedVehicle.label}</p></div>
      <div><p class="text-gray-500 font-bold uppercase text-xs">Stops</p><p class="font-bold">${selectedStops.length ? selectedStops.map(s => s.name).join(", ") : "No extra stop"}</p></div>
    `;

    const stopsPrice = selectedStops.map(function (stop) {
      const fee = String(stop.category || "").toLowerCase() === "restaurant" ? RESTAURANT_STOP_FEE : 0;
      return `<div class="flex justify-between gap-4 text-gray-600"><span>Extra Stop (${stop.name})</span><span class="${fee ? 'font-bold text-gray-900' : 'font-bold text-green-700'} whitespace-nowrap">${fee ? '+' + money(fee) : 'Free Stop'}</span></div>`;
    }).join("");

    document.getElementById("price-content").innerHTML = `
      <div class="flex justify-between gap-4 text-gray-600"><span>Base Transfer (${selectedVehicle.label})</span><span class="font-bold text-gray-900 whitespace-nowrap">${money(estimate.base)}</span></div>
      ${stopsPrice}
      <div class="pt-3 border-t flex justify-between gap-4 text-lg font-extrabold"><span>Total Estimate</span><span class="text-green-700 whitespace-nowrap">${money(estimate.total)}</span></div>
    `;
  }

  function formObject() {
    const form = document.getElementById("booking-form");
    const data = new FormData(form);
    const flightTimeKey = String(payload.transfer_type || "").toLowerCase().includes("depart") ? "departure_time" : "arrival_time";
    const flight = {
      flight_number: data.get("flight_number"),
      airline: data.get("airline"),
      arrival_time: "",
      departure_time: ""
    };
    flight[flightTimeKey] = payload.time || "";

    return {
      customer: {
        full_name: data.get("full_name"),
        whatsapp: data.get("whatsapp"),
        email: data.get("email"),
        country: data.get("country")
      },
      flight: flight,
      operational_details: {
        hotel_or_building: data.get("hotel_or_building"),
        meeting_point: data.get("meeting_point"),
        name_sign: data.get("name_sign")
      },
      assistance: {
        baby_seat: data.get("baby_seat") === "on",
        elderly_passenger: data.get("elderly_passenger") === "on",
        wheelchair: data.get("wheelchair") === "on",
        extra_luggage: data.get("extra_luggage") === "on"
      },
      notes: data.get("notes"),
      request_details: {
        ...payload,
        children: Number(data.get("children") || 0),
        selected_stop_place_ids: selectedStops.map(s => s.place_id),
        active_vehicle_tier_id: selectedVehicle.id
      },
      route: response.route,
      selected_vehicle: selectedVehicle,
      selected_stops: selectedStops,
      pricing: {
        currency: "IDR",
        base_price: estimate.base,
        extra_stop_total: estimate.stopFeeTotal,
        total_estimate: estimate.total
      }
    };
  }

  async function submitBooking() {
    const form = document.getElementById("booking-form");
    if (!form.reportValidity()) return;

    const button = document.getElementById("submit-booking");
    const status = document.getElementById("submit-status");
    button.disabled = true;
    button.textContent = "Saving booking...";
    status.textContent = "Creating your booking...";

    try {
      const res = await fetch("/api/airport-transfer/bookings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(formObject())
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || "Failed to create booking");
      sessionStorage.setItem("last_airport_transfer_booking_code", data.booking_code);
      status.textContent = "Booking created: " + data.booking_code + ". Opening WhatsApp...";
      window.location.href = data.whatsapp_url;
    } catch (err) {
      status.textContent = err.message || "Something went wrong.";
      button.disabled = false;
      button.textContent = "Confirm Booking";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    if (!initState()) {
      document.getElementById("empty-state").classList.remove("hidden");
      return;
    }
    document.getElementById("booking-page").classList.remove("hidden");
    renderSummary();
    document.getElementById("submit-booking").addEventListener("click", submitBooking);
  });
})();
