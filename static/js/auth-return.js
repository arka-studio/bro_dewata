(function () {
  "use strict";

  const DRAFT_KEY = "brodewata_booking_draft";

  function authState() {
    return window.BRO_DEWATA_CUSTOMER_AUTH || { isAuthenticated: false };
  }

  function isAuthenticated() {
    return Boolean(authState().isAuthenticated);
  }

  function currentUrl() {
    return window.location.pathname + window.location.search + window.location.hash;
  }

  function safeLocalUrl(value) {
    const fallback = currentUrl() || "/";
    const candidate = String(value || fallback).trim() || fallback;
    try {
      const parsed = new URL(candidate, window.location.origin);
      if (parsed.origin !== window.location.origin) return "/";
      if (parsed.pathname.startsWith("/admin") || parsed.pathname.startsWith("/api")) return "/";
      if (["/login", "/register", "/forgot-password", "/logout"].includes(parsed.pathname)) return "/";
      return parsed.pathname + parsed.search + parsed.hash;
    } catch (_) {
      return fallback.startsWith("/") && !fallback.startsWith("//") ? fallback : "/";
    }
  }

  function setupMobileNav() {
    const toggle = document.getElementById("mobile-toggle");
    const menu = document.getElementById("mobile-menu");
    if (!toggle || !menu || toggle.dataset.bdAuthReturnBound === "true") return;
    toggle.dataset.bdAuthReturnBound = "true";
    toggle.addEventListener("click", function () {
      menu.classList.toggle("open");
    });
  }

  function inferService() {
    const path = window.location.pathname;
    if (path.includes("airport-transfer")) return "airport_transfer";
    if (path.includes("private-drop-off")) return "private_drop_off";
    if (path.includes("/packages/custom")) return "custom_package";
    if (path.includes("/packages")) return "package";
    return "booking";
  }

  function syncAirportTransferState() {
    if (!window.location.pathname.startsWith("/transportation/airport-transfer/result")) return {};

    const extra = {};
    try {
      const formInput = document.getElementById("form-selected-stop-place-ids");
      const selectedStopIds = formInput
        ? formInput.value.split(",").map(function (item) { return item.trim(); }).filter(Boolean)
        : [];
      const rawPayload = sessionStorage.getItem("last_search_payload");
      if (rawPayload) {
        const payload = JSON.parse(rawPayload);
        payload.selected_stop_place_ids = selectedStopIds;
        if (window.activeVehicleTierId) payload.active_vehicle_tier_id = window.activeVehicleTierId;
        sessionStorage.setItem("last_search_payload", JSON.stringify(payload));
        extra.search_payload = payload;
      }
      if (window.activeVehicleTierId) {
        sessionStorage.setItem("brodewata_active_vehicle_tier_id", window.activeVehicleTierId);
        extra.active_vehicle_tier_id = window.activeVehicleTierId;
      }
    } catch (error) {
      console.warn("[Bro Dewata] Could not sync airport transfer state", error);
    }
    return extra;
  }

  function saveDraft(intent) {
    const extra = syncAirportTransferState();
    const draft = {
      intent: intent || "continue_booking",
      service: inferService(),
      return_url: safeLocalUrl(currentUrl()),
      path: window.location.pathname,
      scroll_y: window.scrollY || 0,
      saved_at: Date.now(),
      extra: extra
    };
    try {
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
    } catch (error) {
      console.warn("[Bro Dewata] Could not save booking draft", error);
    }
    return draft;
  }

  function redirectToLogin(intent) {
    const draft = saveDraft(intent);
    window.location.href = "/login?next=" + encodeURIComponent(draft.return_url || currentUrl());
  }

  function requireAuth(intent) {
    if (isAuthenticated()) return true;
    redirectToLogin(intent);
    return false;
  }

  function wrapKnownHandlers() {
    ["handleContinueBooking", "continueBooking", "handlePayNow", "payNow", "startCheckout", "openCheckout"].forEach(function (name) {
      const original = window[name];
      if (typeof original !== "function" || original.__bdAuthReturnWrapped) return;
      const wrapped = function () {
        if (!requireAuth(name)) return false;
        return original.apply(this, arguments);
      };
      wrapped.__bdAuthReturnWrapped = true;
      window[name] = wrapped;
    });
  }

  function restoreAfterLogin() {
    let draft = null;
    try {
      const raw = sessionStorage.getItem(DRAFT_KEY);
      if (!raw) return;
      draft = JSON.parse(raw);
    } catch (_) {
      return;
    }

    if (!draft || draft.path !== window.location.pathname) return;

    const applyAirportState = function () {
      const savedTier = sessionStorage.getItem("brodewata_active_vehicle_tier_id") || (draft.extra && draft.extra.active_vehicle_tier_id);
      if (savedTier && typeof window.selectVehicleTier === "function") {
        window.selectVehicleTier(savedTier);
      }
    };

    applyAirportState();
    window.setTimeout(applyAirportState, 300);
    window.setTimeout(applyAirportState, 900);
    window.setTimeout(function () {
      if (Number.isFinite(Number(draft.scroll_y))) window.scrollTo(0, Number(draft.scroll_y));
      showToast("Welcome back, your booking details are restored.");
      try { sessionStorage.removeItem(DRAFT_KEY); } catch (_) {}
    }, 1000);
  }

  function showToast(message) {
    if (!message || document.getElementById("bd-auth-return-toast")) return;
    const toast = document.createElement("div");
    toast.id = "bd-auth-return-toast";
    toast.textContent = message;
    toast.style.cssText = "position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:9999;max-width:min(92vw,420px);padding:12px 16px;border-radius:999px;background:#111827;color:#fff;font:700 13px/1.35 Inter,system-ui,sans-serif;box-shadow:0 16px 38px rgba(17,24,39,.22);text-align:center;";
    document.body.appendChild(toast);
    window.setTimeout(function () {
      toast.style.opacity = "0";
      toast.style.transition = "opacity .25s ease";
      window.setTimeout(function () { toast.remove(); }, 280);
    }, 3600);
  }

  document.addEventListener("click", function (event) {
    const trigger = event.target.closest("[data-require-customer-auth], [data-bd-require-auth]");
    if (!trigger || isAuthenticated()) return;
    event.preventDefault();
    const href = trigger.getAttribute("href");
    if (href && href.startsWith("/")) {
      saveDraft(trigger.dataset.intent || "protected_action").return_url = safeLocalUrl(href);
    }
    redirectToLogin(trigger.dataset.intent || "protected_action");
  }, true);

  window.BroDewataAuthReturn = {
    isAuthenticated: isAuthenticated,
    requireAuth: requireAuth,
    redirectToLogin: redirectToLogin,
    saveDraft: saveDraft,
    currentUrl: currentUrl
  };

  function boot() {
    setupMobileNav();
    wrapKnownHandlers();
    restoreAfterLogin();
    window.setTimeout(wrapKnownHandlers, 250);
    window.setTimeout(wrapKnownHandlers, 1000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();
