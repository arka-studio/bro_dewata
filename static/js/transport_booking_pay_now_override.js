(function () {
  const ROUNDING_UNIT = 50000;
  const RESTAURANT_STOP_FEE = 50000;

  function roundUp(value) {
    return Math.ceil((Number(value) || 0) / ROUNDING_UNIT) * ROUNDING_UNIT;
  }

  function serviceType(payload, response) {
    return String((payload && payload.service_type) || (response && response.service_type) || "airport_transfer");
  }

  function isDropOff(service) {
    return service === "private_drop_off";
  }

  function findStop(response, stopId) {
    const optionalStops = (response && response.optional_stops) || {};
    for (const cat in optionalStops) {
      const found = (optionalStops[cat] || []).find(function (item) {
        return item.place_id === stopId;
      });
      if (found) return found;
    }
    return null;
  }

  function selectedVehicle(payload, response) {
    const activeTierId = sessionStorage.getItem("airport_transfer_active_vehicle_tier_id")
      || payload.active_vehicle_tier_id
      || (response.recommended_tier && response.recommended_tier.id);
    return (response.vehicle_options || []).find(function (v) {
      return v.id === activeTierId;
    }) || response.recommended_tier || (response.vehicle_options || [])[0] || {};
  }

  function basePrice(vehicle, dropOff) {
    const breakdown = (vehicle && vehicle.price_breakdown) || {};
    if (dropOff) return Number(breakdown.total || vehicle.price || breakdown.subtotal || breakdown.raw_price || breakdown.base_price || 0);
    return Number(breakdown.raw_price || breakdown.base_price || vehicle.price || 0);
  }

  function buildBookingPayload() {
    const rawPayload = sessionStorage.getItem("last_search_payload");
    const rawResponse = sessionStorage.getItem("last_search_response");
    if (!rawPayload || !rawResponse) throw new Error("Booking data not found. Please start again.");

    const payload = JSON.parse(rawPayload);
    const response = JSON.parse(rawResponse);
    const service = serviceType(payload, response);
    const dropOff = isDropOff(service);
    const vehicle = selectedVehicle(payload, response);
    const stopIds = payload.selected_stop_place_ids || [];
    const stops = dropOff ? [] : stopIds.map(function (id) { return findStop(response, id); }).filter(Boolean);
    const stopFeeTotal = stops.reduce(function (sum, stop) {
      return sum + (String(stop.category || "").toLowerCase() === "restaurant" ? RESTAURANT_STOP_FEE : 0);
    }, 0);
    const base = basePrice(vehicle, dropOff);
    const total = roundUp(base + (dropOff ? 0 : stopFeeTotal));

    const form = document.getElementById("booking-form");
    const data = new FormData(form);
    const flightTimeKey = String(payload.transfer_type || "").toLowerCase().includes("depart") ? "departure_time" : "arrival_time";
    const flight = { flight_number: "", airline: "", arrival_time: "", departure_time: "" };
    if (!dropOff) {
      flight.flight_number = data.get("flight_number");
      flight.airline = data.get("airline");
      flight[flightTimeKey] = payload.time || "";
    }

    return {
      service_type: service,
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
        name_sign: dropOff ? "" : data.get("name_sign"),
        pickup_detail: data.get("hotel_or_building"),
        dropoff_detail: data.get("meeting_point")
      },
      assistance: {
        baby_seat: data.get("baby_seat") === "on",
        elderly_passenger: data.get("elderly_passenger") === "on",
        wheelchair: data.get("wheelchair") === "on",
        extra_luggage: data.get("extra_luggage") === "on"
      },
      notes: [payload.notes || "", data.get("notes") || ""].filter(Boolean).join("\n"),
      request_details: {
        ...payload,
        service_type: service,
        children: Number(data.get("children") || 0),
        selected_stop_place_ids: stops.map(function (s) { return s.place_id; }),
        active_vehicle_tier_id: vehicle.id
      },
      route: response.route,
      selected_vehicle: vehicle,
      selected_stops: stops,
      pricing: {
        currency: "IDR",
        base_price: base,
        extra_stop_total: dropOff ? 0 : stopFeeTotal,
        total_estimate: total,
        pricing_source: dropOff ? "private_drop_off_result" : "airport_transfer_result",
        is_estimate: true
      }
    };
  }

  async function payNow(event) {
    const button = document.getElementById("submit-booking");
    const status = document.getElementById("submit-status");
    const form = document.getElementById("booking-form");
    if (!button || !form) return;

    event.preventDefault();
    event.stopImmediatePropagation();
    if (!form.reportValidity()) return;

    button.disabled = true;
    button.textContent = "Creating payment...";
    if (status) status.textContent = "Creating your booking and secure payment link...";

    try {
      const res = await fetch("/api/airport-transfer/bookings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildBookingPayload())
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || "Failed to create booking");

      sessionStorage.setItem("last_transport_booking_code", data.booking_code);
      if (data.payment_code) sessionStorage.setItem("last_transport_payment_code", data.payment_code);

      const paymentUrl = data.payment_redirect_url || data.payment_status_url;
      if (paymentUrl) {
        if (status) status.textContent = "Booking created: " + data.booking_code + ". Redirecting to secure payment...";
        window.location.href = paymentUrl;
        return;
      }

      if (status) status.textContent = "Payment link is not available yet. Opening WhatsApp support...";
      window.location.href = data.whatsapp_url;
    } catch (err) {
      if (status) status.textContent = err.message || "Something went wrong.";
      button.disabled = false;
      button.textContent = "Pay Now";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    const button = document.getElementById("submit-booking");
    if (!button) return;
    button.textContent = "Pay Now";
    button.addEventListener("click", payNow, true);
  });
})();
