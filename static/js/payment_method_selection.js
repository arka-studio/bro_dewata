(function () {
  const bookingId = document.body.dataset.bookingId;
  const buttons = Array.from(document.querySelectorAll(".payment-method-card"));
  const statusEl = document.getElementById("payment-status");
  const errorEl = document.getElementById("payment-error");
  let isProcessing = false;

  function setProcessing(active, label) {
    isProcessing = active;
    buttons.forEach(function (button) {
      button.disabled = active;
      if (active && button.dataset.methodLabel === label) {
        button.classList.add("border-green-700", "ring-2", "ring-green-100");
      } else {
        button.classList.remove("border-green-700", "ring-2", "ring-green-100");
      }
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

  async function openSnap(paymentMethod, label) {
    if (isProcessing) return;
    setError("");
    setStatus("Preparing " + label + " payment...");
    setProcessing(true, label);

    try {
      const response = await fetch("/api/bookings/" + encodeURIComponent(bookingId) + "/snap-token", {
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

      if (!data.snap_token) {
        throw new Error("Snap token is missing from the payment response.");
      }

      if (!window.snap || typeof window.snap.pay !== "function") {
        throw new Error("Midtrans Snap is not loaded. Please refresh the page.");
      }

      setStatus("Opening Midtrans Snap for " + label + "...");

      const snapOptions = {
        enabledPayments: data.enabled_payments || [],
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
          setProcessing(false, label);
          setStatus("Payment window was closed. Choose a method again when you are ready.");
        }
      };

      if (paymentMethod === "gopay") {
        snapOptions.uiMode = "auto";
      }

      window.snap.pay(data.snap_token, snapOptions);
    } catch (error) {
      setProcessing(false, label);
      setStatus("");
      setError(error.message || "Something went wrong while preparing payment.");
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        openSnap(button.dataset.paymentMethod, button.dataset.methodLabel || "selected");
      });
    });
  });
})();
