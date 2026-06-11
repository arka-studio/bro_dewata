(function () {
  const ENDPOINT = "/api/client-error-log";
  const GOOGLE_MAPS_SCRIPT_PATTERN = "maps.googleapis.com/maps/api/js";

  const ERROR_EXPLANATIONS = {
    GoogleMapsAuthFailure:
      "Google Maps authentication failed. Usually caused by invalid API key, API restriction, billing, or HTTP referrer/domain restriction.",
    GoogleMapsScriptLoadError:
      "Google Maps script failed to load from the browser. Check network, blocked script, API key restriction, or referrer/domain restriction.",
    GoogleMapsNotAvailableAfterLoad:
      "Google Maps script tag exists, but window.google.maps is still unavailable after waiting. Check API key, enabled APIs, billing, and browser console.",
    GoogleMapsJavaScriptError:
      "A JavaScript error related to Google Maps was detected on the page.",
    UnhandledPromiseRejection:
      "A browser promise failed without being handled. Check the message and stack in the log payload.",
  };

  function sanitizeScriptSrc(src) {
    if (!src) return "";
    try {
      const url = new URL(src, window.location.href);
      if (url.searchParams.has("key")) {
        url.searchParams.set("key", "[REDACTED]");
      }
      return url.toString();
    } catch (error) {
      return String(src).replace(/key=([^&]+)/i, "key=[REDACTED]");
    }
  }

  function getGoogleMapsScriptSrc() {
    const script = document.querySelector(`script[src*="${GOOGLE_MAPS_SCRIPT_PATTERN}"]`);
    return script ? sanitizeScriptSrc(script.src) : "";
  }

  function logClientError(payload) {
    const safePayload = {
      source: payload.source || "browser",
      code: payload.code || "ClientError",
      message: payload.message || "",
      explanation: payload.explanation || ERROR_EXPLANATIONS[payload.code] || "Client-side error reported from browser.",
      page_path: window.location.pathname,
      page_url: window.location.href,
      referrer: document.referrer || "",
      user_agent: navigator.userAgent,
      google_maps_script_src: payload.google_maps_script_src || getGoogleMapsScriptSrc(),
      has_google_object: Boolean(window.google && window.google.maps),
      timestamp: new Date().toISOString(),
      extra: payload.extra || {},
    };

    // Keep API keys out of terminal logs.
    if (safePayload.page_url) {
      safePayload.page_url = safePayload.page_url.replace(/key=([^&]+)/i, "key=[REDACTED]");
    }

    console.error("[BroDewata Client Error]", safePayload);

    try {
      fetch(ENDPOINT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(safePayload),
        keepalive: true,
      }).catch(function () {});
    } catch (error) {
      // Do not throw from the logger itself.
    }
  }

  window.broDewataLogClientError = logClientError;

  const previousGoogleMapsAuthFailure = window.gm_authFailure;
  window.gm_authFailure = function () {
    logClientError({
      source: "google_maps_auth",
      code: "GoogleMapsAuthFailure",
      message: "Google Maps API auth failure callback was triggered.",
      explanation: ERROR_EXPLANATIONS.GoogleMapsAuthFailure,
    });

    if (typeof previousGoogleMapsAuthFailure === "function") {
      previousGoogleMapsAuthFailure();
    }
  };

  window.addEventListener(
    "error",
    function (event) {
      const target = event.target;
      const targetSrc = target && target.src ? String(target.src) : "";

      if (targetSrc.includes(GOOGLE_MAPS_SCRIPT_PATTERN)) {
        logClientError({
          source: "google_maps_script",
          code: "GoogleMapsScriptLoadError",
          message: "Google Maps script failed to load.",
          explanation: ERROR_EXPLANATIONS.GoogleMapsScriptLoadError,
          google_maps_script_src: sanitizeScriptSrc(targetSrc),
        });
        return;
      }

      const message = event.message || "";
      const source = event.filename || "";
      const isGoogleMapsError =
        message.toLowerCase().includes("google") ||
        message.toLowerCase().includes("maps") ||
        source.includes("maps.googleapis.com") ||
        source.includes("maps.gstatic.com");

      if (isGoogleMapsError) {
        logClientError({
          source: "browser_error",
          code: "GoogleMapsJavaScriptError",
          message: message,
          explanation: ERROR_EXPLANATIONS.GoogleMapsJavaScriptError,
          extra: {
            filename: sanitizeScriptSrc(source),
            lineno: event.lineno || null,
            colno: event.colno || null,
          },
        });
      }
    },
    true
  );

  window.addEventListener("unhandledrejection", function (event) {
    const reason = event.reason || {};
    const message = reason.message || String(reason || "");
    const stack = reason.stack || "";
    const isGoogleMapsRelated =
      message.toLowerCase().includes("google") ||
      message.toLowerCase().includes("maps") ||
      stack.includes("maps.googleapis.com") ||
      stack.includes("maps.gstatic.com");

    if (isGoogleMapsRelated) {
      logClientError({
        source: "unhandledrejection",
        code: "UnhandledPromiseRejection",
        message: message,
        explanation: ERROR_EXPLANATIONS.UnhandledPromiseRejection,
        extra: { stack: stack.slice(0, 1200) },
      });
    }
  });

  window.addEventListener("load", function () {
    const hasGoogleMapsScript = Boolean(
      document.querySelector(`script[src*="${GOOGLE_MAPS_SCRIPT_PATTERN}"]`)
    );

    if (!hasGoogleMapsScript) return;

    window.setTimeout(function () {
      if (!(window.google && window.google.maps)) {
        logClientError({
          source: "google_maps_availability_check",
          code: "GoogleMapsNotAvailableAfterLoad",
          message: "Google Maps object is not available 8 seconds after page load.",
          explanation: ERROR_EXPLANATIONS.GoogleMapsNotAvailableAfterLoad,
        });
      }
    }, 8000);
  });
})();
