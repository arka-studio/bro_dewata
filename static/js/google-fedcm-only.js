const googleButton = document.getElementById("google-auth-button");
const alertBox = document.getElementById("auth-alert");
const nextUrl = window.BRO_DEWATA_AUTH_NEXT || "/";

let configPromise = null;

function setAlert(type, message) {
  if (!alertBox) return;
  alertBox.classList.remove("hidden");
  alertBox.textContent = message;
  alertBox.dataset.type = type;
}

function clearAlert() {
  if (!alertBox) return;
  alertBox.textContent = "";
  alertBox.classList.add("hidden");
  delete alertBox.dataset.type;
}

function setButtonLoading(isLoading) {
  if (!googleButton) return;
  if (isLoading) {
    googleButton.dataset.originalLabel = googleButton.textContent.trim();
    googleButton.disabled = true;
    googleButton.classList.add("opacity-60", "cursor-not-allowed");
    const label = googleButton.querySelector("span:last-child");
    if (label) label.textContent = "Opening Google...";
  } else {
    googleButton.disabled = false;
    googleButton.classList.remove("opacity-60", "cursor-not-allowed");
    const label = googleButton.querySelector("span:last-child");
    if (label) label.textContent = "Continue with Google";
  }
}

function isFedCmAvailable() {
  return Boolean("IdentityCredential" in window && navigator.credentials?.get);
}

async function loadGoogleConfig() {
  if (window.BRO_DEWATA_GOOGLE_CLIENT_ID) {
    return {
      available: true,
      clientId: window.BRO_DEWATA_GOOGLE_CLIENT_ID,
      configURL: window.BRO_DEWATA_GOOGLE_FEDCM_CONFIG_URL || "https://accounts.google.com/gsi/fedcm.json",
    };
  }

  if (!configPromise) {
    configPromise = fetch("/api/auth/google-config", {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    })
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null);
  }

  const config = await configPromise;
  if (!config?.available || !config?.clientId) {
    return { available: false };
  }

  return {
    available: true,
    clientId: config.clientId,
    configURL: config.configURL || "https://accounts.google.com/gsi/fedcm.json",
  };
}

async function createBackendSession(googleToken) {
  const response = await fetch("/api/auth/verify-token", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({ credential: googleToken, next: nextUrl }),
  });

  let payload = {};
  try {
    payload = await response.json();
  } catch (_) {
    payload = {};
  }

  if (!response.ok) {
    throw new Error(payload.detail || "Unable to create Google session.");
  }

  window.location.href = payload.redirect_to || nextUrl || "/";
}

async function handleGoogleFedCmOnlyClick(event) {
  event.preventDefault();
  event.stopImmediatePropagation();

  clearAlert();

  if (!isFedCmAvailable()) {
    setAlert(
      "error",
      "Google native sign-in is not available in this browser. Please use email/password for now."
    );
    return;
  }

  const config = await loadGoogleConfig();
  if (!config.available) {
    setAlert("error", "Google login is not configured yet. Please check GOOGLE_OAUTH_CLIENT_ID on the server.");
    return;
  }

  setButtonLoading(true);

  try {
    const credential = await navigator.credentials.get({
      identity: {
        providers: [
          {
            configURL: config.configURL,
            clientId: config.clientId,
            fields: ["name", "email", "picture"],
          },
        ],
        mode: "active",
      },
    });

    if (!credential?.token) {
      throw new Error("Google did not return an identity token.");
    }

    await createBackendSession(credential.token);
  } catch (error) {
    if (error?.name === "NotAllowedError" || error?.name === "AbortError") {
      setAlert("error", "Google native sign-in was cancelled or blocked by the browser.");
    } else {
      setAlert("error", error?.message || "Google native sign-in failed. Please try again.");
    }
  } finally {
    setButtonLoading(false);
  }
}

if (googleButton) {
  // Capture phase prevents the older Firebase popup fallback from opening accounts.google.com.
  googleButton.addEventListener("click", handleGoogleFedCmOnlyClick, true);
}
