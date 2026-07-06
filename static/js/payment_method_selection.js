(function () {
  const bookingId = document.body.dataset.bookingId;
  const groupCards = Array.from(document.querySelectorAll(".payment-group-card"));
  const groupToggles = Array.from(document.querySelectorAll(".payment-group-toggle"));
  const methodButtons = Array.from(document.querySelectorAll(".payment-method-option"));
  const statusEl = document.getElementById("payment-status");
  const errorEl = document.getElementById("payment-error");
  let isProcessing = false;
  let activeMethod = null;

  function setGroupOpen(card, open) {
    card.classList.toggle("is-open", open);
    const toggle = card.querySelector(".payment-group-toggle");
    if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function openOnlyGroup(card) {
    groupCards.forEach(function (item) {
      setGroupOpen(item, item === card);
    });
  }

  function setProcessing(active, methodId) {
    isProcessing = active;
    groupToggles.forEach(function (button) {
      button.disabled = active;
    });
    methodButtons.forEach(function (button) {
      button.disabled = active;
      button.classList.toggle("is-active", active && button.dataset.paymentMethod === methodId);
    });
  }

  function setStatus(message) {
    if (statusEl) statusEl.textContent = message || "";
  }

  function setError(message) {
    if (!errorEl) return;
    if (!message) {
      errorEl.textContent = "";
      errorEl.classList.add("hidden");
      return;
    }
    errorEl.textContent = message;
    errorEl.classList.remove("hidden");
  }

  function redirectTo(url, fallback) {
    window.location.href = url || fallback || "/";
  }

  function extractCheckoutAction(data) {
    const payment = data.payment || {};
    const nestedAction = payment.checkout_action || {};
    const action = data.checkout_action || nestedAction || {};
    if (!action.type && (data.snap_token || action.snap_token)) {
      action.type = "midtrans_snap";
    }
    if (!action.snap_token && data.snap_token) {
      action.snap_token = data.snap_token;
    }
    if (!action.redirect_url && data.redirect_url) {
      action.redirect_url = data.redirect_url;
    }
    if (!action.enabled_payments && data.enabled_payments) {
      action.enabled_payments = data.enabled_payments;
    }
    return action;
  }

  function paymentEndpoint() {
    return "/api/bookings/" + encodeURIComponent(bookingId) + "/payment-" + "intent";
  }

  async function openSnap(paymentMethod, label) {
    if (isProcessing) return;
    activeMethod = paymentMethod;
    setError("");
    setStatus("Preparing " + label + " payment...");
    setProcessing(true, paymentMethod);

    try {
      const response = await fetch(paymentEndpoint(), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ payment_method: paymentMethod })
      });

      const data = await response.json().catch(function () {
        return {};
      });

      if (!response.ok || !data.ok) {
        throw new Error(data.detail || "Failed to prepare payment.");
      }

      const action = extractCheckoutAction(data);
      if (action.type !== "midtrans_snap") {
        throw new Error("Selected payment method is not available in this checkout yet.");
      }

      const snapToken = action.snap_token || data.snap_token;
      if (!snapToken) {
        throw new Error("Snap token is missing from the payment response.");
      }

      if (!window.snap || typeof window.snap.pay !== "function") {
        throw new Error("Secure checkout is not loaded. Please refresh the page.");
      }

      setStatus("Opening secure checkout for " + label + "...");

      const snapOptions = {
        enabledPayments: action.enabled_payments || data.enabled_payments || [],
        onSuccess: function () {
          redirectTo(data.finish_url, data.payment_status_url);
        },
        onPending: function () {
          redirectTo(data.unfinish_url, data.payment_status_url);
        },
        onError: function () {
          redirectTo(data.error_url, data.payment_status_url);
        },
        onClose: function () {
          setProcessing(false, activeMethod);
          setStatus("Payment window was closed. Choose a method again when you are ready.");
        }
      };

      if (paymentMethod === "gopay") {
        snapOptions.uiMode = "auto";
      }

      window.snap.pay(snapToken, snapOptions);
    } catch (error) {
      setProcessing(false, activeMethod);
      setStatus("");
      setError(error.message || "Something went wrong while preparing payment.");
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    groupToggles.forEach(function (toggle) {
      toggle.addEventListener("click", function () {
        if (isProcessing) return;
        const card = toggle.closest(".payment-group-card");
        if (!card) return;
        const shouldOpen = !card.classList.contains("is-open");
        if (shouldOpen) openOnlyGroup(card);
      });
    });

    methodButtons.forEach(function (button) {
      button.addEventListener("click", function () {
        if (isProcessing) return;
        const groupCard = button.closest(".payment-group-card");
        if (groupCard) openOnlyGroup(groupCard);
        openSnap(button.dataset.paymentMethod, button.dataset.methodLabel || "selected");
      });
    });
  });
})();
