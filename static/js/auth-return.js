(function () {
  "use strict";

  var DRAFT_KEY = "brodewata_booking_draft";

  function loggedIn() {
    return Boolean(window.BRO_DEWATA_CUSTOMER_AUTH && window.BRO_DEWATA_CUSTOMER_AUTH.isAuthenticated);
  }

  function returnUrl() {
    return window.location.pathname + window.location.search + window.location.hash;
  }

  function setupMobileMenu() {
    var toggle = document.getElementById("mobile-toggle");
    var menu = document.getElementById("mobile-menu");
    if (!toggle || !menu || toggle.dataset.boundAuthReturn === "1") return;
    toggle.dataset.boundAuthReturn = "1";
    toggle.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopImmediatePropagation();
      menu.classList.toggle("open");
      toggle.setAttribute("aria-expanded", menu.classList.contains("open") ? "true" : "false");
    }, true);
  }

  function applyExploreMobileSearchLayout() {
    if (window.location.pathname !== "/explore-experience") return;
    if (document.getElementById("bd-explore-mobile-search-layout")) return;
    var style = document.createElement("style");
    style.id = "bd-explore-mobile-search-layout";
    style.textContent = "@media(max-width:760px){#search-form.search-box{height:58px!important;min-height:58px!important;flex-wrap:nowrap!important;border-radius:999px!important;padding:0!important;}#search-form.search-box button{display:none!important;}#search-form.search-box input{height:100%!important;padding-right:22px!important;}#search-form.search-box span{flex:0 0 auto;}}";
    document.head.appendChild(style);
  }

  function syncAirportResult() {
    if (!window.location.pathname.startsWith("/transportation/airport-transfer/result")) return;
    try {
      var stopInput = document.getElementById("form-selected-stop-place-ids");
      var selectedStops = stopInput ? stopInput.value.split(",").map(function (value) { return value.trim(); }).filter(Boolean) : [];
      var rawPayload = sessionStorage.getItem("last_search_payload");
      if (rawPayload) {
        var payload = JSON.parse(rawPayload);
        payload.selected_stop_place_ids = selectedStops;
        payload.active_vehicle_tier_id = window.activeVehicleTierId || payload.active_vehicle_tier_id || "";
        sessionStorage.setItem("last_search_payload", JSON.stringify(payload));
      }
      if (window.activeVehicleTierId) {
        sessionStorage.setItem("brodewata_active_vehicle_tier_id", window.activeVehicleTierId);
      }
    } catch (error) {
      console.warn("[Bro Dewata] Failed to keep booking state", error);
    }
  }

  function saveAndLogin(intent) {
    syncAirportResult();
    try {
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify({
        intent: intent || "continue_booking",
        path: window.location.pathname,
        scroll_y: window.scrollY || 0,
        saved_at: Date.now()
      }));
    } catch (_) {}
    window.location.assign("/login?next=" + encodeURIComponent(returnUrl()));
  }

  function requireCustomer(intent) {
    if (loggedIn()) return true;
    saveAndLogin(intent);
    return false;
  }

  function wrapBookingHandlers() {
    ["handleContinueBooking", "continueBooking", "handlePayNow", "payNow", "startCheckout", "openCheckout"].forEach(function (name) {
      var original = window[name];
      if (typeof original !== "function" || original.__authReturnWrapped) return;
      window[name] = function () {
        if (!requireCustomer(name)) return false;
        return original.apply(this, arguments);
      };
      window[name].__authReturnWrapped = true;
    });
  }

  function restoreAfterLogin() {
    var draft = null;
    try {
      draft = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "null");
    } catch (_) {}
    if (!draft || draft.path !== window.location.pathname) return;

    var restoreVehicle = function () {
      var tierId = sessionStorage.getItem("brodewata_active_vehicle_tier_id");
      if (!tierId || typeof window.selectVehicleTier !== "function" || !window.searchResponse) return;
      try { window.selectVehicleTier(tierId); } catch (_) {}
    };

    window.setTimeout(restoreVehicle, 300);
    window.setTimeout(restoreVehicle, 900);
    window.setTimeout(function () {
      if (Number.isFinite(Number(draft.scroll_y))) window.scrollTo(0, Number(draft.scroll_y));
      showToast("Welcome back, your booking details are restored.");
      try { sessionStorage.removeItem(DRAFT_KEY); } catch (_) {}
    }, 1000);
  }

  function showToast(message) {
    if (!message || document.getElementById("bd-auth-return-toast")) return;
    var toast = document.createElement("div");
    toast.id = "bd-auth-return-toast";
    toast.textContent = message;
    toast.style.cssText = "position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:9999;max-width:min(92vw,420px);padding:12px 16px;border-radius:999px;background:#111827;color:#fff;font:700 13px/1.35 Inter,system-ui,sans-serif;box-shadow:0 16px 38px rgba(17,24,39,.22);text-align:center;";
    document.body.appendChild(toast);
    window.setTimeout(function () { toast.remove(); }, 3600);
  }

  window.BroDewataAuthReturn = {
    isAuthenticated: loggedIn,
    requireAuth: requireCustomer,
    redirectToLogin: saveAndLogin,
    currentUrl: returnUrl
  };

  function boot() {
    setupMobileMenu();
    applyExploreMobileSearchLayout();
    wrapBookingHandlers();
    restoreAfterLogin();
    window.setTimeout(wrapBookingHandlers, 250);
    window.setTimeout(wrapBookingHandlers, 1000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();
