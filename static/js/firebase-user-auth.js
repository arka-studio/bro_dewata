import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.5/firebase-app.js";
import {
  getAuth,
  createUserWithEmailAndPassword,
  signInWithEmailAndPassword,
  signInWithPopup,
  GoogleAuthProvider,
  OAuthProvider,
  sendEmailVerification,
  sendPasswordResetEmail,
  updateProfile,
} from "https://www.gstatic.com/firebasejs/10.12.5/firebase-auth.js";

const firebaseConfig = window.BRO_DEWATA_FIREBASE_CONFIG || {};
const nextUrl = window.BRO_DEWATA_AUTH_NEXT || "/";

const form = document.getElementById("auth-form");
const alertBox = document.getElementById("auth-alert");
const submitButton = document.getElementById("auth-submit");
const googleButton = document.getElementById("google-auth-button");
const appleButton = document.getElementById("apple-auth-button");

let auth = null;
let googleFedCmConfigPromise = null;

function injectCompactMobileAuthStyles() {
  if (document.getElementById("auth-mobile-compact-style")) return;

  const style = document.createElement("style");
  style.id = "auth-mobile-compact-style";
  style.textContent = `
    body.auth-page #auth-submit,
    body.auth-page .auth-primary-button,
    body.auth-page .auth-social-button {
      border-radius: 16px !important;
    }

    @media (max-width: 900px) {
      html,
      body.auth-page {
        height: auto !important;
        min-height: 100% !important;
        overflow-x: hidden !important;
        overflow-y: auto !important;
      }
      body.auth-page .auth-shell {
        min-height: 100svh !important;
        overflow-x: hidden !important;
        overflow-y: auto !important;
        background-position: center top !important;
      }
      body.auth-page .auth-mobile-header,
      body.auth-page .auth-mobile-brand {
        display: none !important;
      }
      body.auth-page .auth-main {
        min-height: 100svh !important;
        align-items: center !important;
        justify-content: center !important;
        padding: max(10px, env(safe-area-inset-top)) 14px max(28px, env(safe-area-inset-bottom)) !important;
      }
      body.auth-page .auth-card {
        max-width: 430px !important;
        max-height: none !important;
        margin: auto !important;
        padding: 18px 22px 18px !important;
        border-radius: 24px !important;
        box-shadow: 0 16px 42px rgba(17, 24, 39, 0.12) !important;
        overflow: visible !important;
      }
      body.auth-page .auth-heading {
        margin-bottom: 13px !important;
      }
      body.auth-page .auth-eyebrow {
        margin-bottom: 8px !important;
        font-size: 11px !important;
        letter-spacing: 0.16em !important;
      }
      body.auth-page .auth-title {
        margin-bottom: 8px !important;
        font-size: 32px !important;
        line-height: 1.06 !important;
      }
      body.auth-page .auth-subtitle {
        font-size: 13px !important;
        line-height: 1.38 !important;
      }
      body.auth-page #auth-alert:not(.hidden) {
        margin-bottom: 10px !important;
        padding: 9px 12px !important;
        border-radius: 14px !important;
        font-size: 12px !important;
        line-height: 1.32 !important;
      }
      body.auth-page .auth-form {
        gap: 8px !important;
      }
      body.auth-page .auth-input {
        height: 40px !important;
        border-radius: 15px !important;
        padding-left: 43px !important;
        font-size: 13px !important;
      }
      body.auth-page .auth-field-icon {
        left: 15px !important;
        font-size: 20px !important;
      }
      body.auth-page .auth-password-toggle {
        right: 8px !important;
        width: 32px !important;
        height: 32px !important;
      }
      body.auth-page .auth-password-toggle .material-symbols-outlined {
        font-size: 20px !important;
      }
      body.auth-page .auth-copy {
        font-size: 11px !important;
        line-height: 1.35 !important;
        margin: 0 !important;
      }
      body.auth-page .auth-row {
        margin: 0 !important;
        gap: 10px !important;
      }
      body.auth-page .auth-check,
      body.auth-page .auth-link {
        font-size: 12px !important;
      }
      body.auth-page .auth-check input {
        width: 17px !important;
        height: 17px !important;
      }
      body.auth-page #auth-submit,
      body.auth-page .auth-primary-button {
        height: 42px !important;
        font-size: 12px !important;
        letter-spacing: 0.11em !important;
        box-shadow: 0 10px 22px rgba(0, 110, 46, 0.2) !important;
      }
      body.auth-page .auth-divider {
        margin: 12px 0 8px !important;
        gap: 9px !important;
        font-size: 10px !important;
      }
      body.auth-page .auth-social-stack {
        gap: 8px !important;
      }
      body.auth-page .auth-social-button {
        height: 42px !important;
        font-size: 12px !important;
        gap: 9px !important;
      }
      body.auth-page .auth-social-button svg {
        width: 19px !important;
        height: 19px !important;
      }
      body.auth-page .auth-footer {
        margin-top: 12px !important;
        font-size: 12px !important;
      }
    }

    @media (max-width: 380px), (max-height: 720px) {
      body.auth-page .auth-main {
        padding: max(8px, env(safe-area-inset-top)) 10px max(24px, env(safe-area-inset-bottom)) !important;
      }
      body.auth-page .auth-card {
        padding: 14px 18px 14px !important;
        border-radius: 22px !important;
      }
      body.auth-page .auth-heading {
        margin-bottom: 10px !important;
      }
      body.auth-page .auth-eyebrow {
        margin-bottom: 6px !important;
        font-size: 10px !important;
      }
      body.auth-page .auth-title {
        margin-bottom: 6px !important;
        font-size: 28px !important;
      }
      body.auth-page .auth-subtitle {
        font-size: 12px !important;
        line-height: 1.32 !important;
      }
      body.auth-page .auth-form {
        gap: 7px !important;
      }
      body.auth-page .auth-input {
        height: 36px !important;
        border-radius: 14px !important;
        padding-left: 40px !important;
        font-size: 12px !important;
      }
      body.auth-page .auth-field-icon {
        left: 14px !important;
        font-size: 18px !important;
      }
      body.auth-page .auth-password-toggle {
        width: 30px !important;
        height: 30px !important;
      }
      body.auth-page #auth-submit,
      body.auth-page .auth-primary-button,
      body.auth-page .auth-social-button {
        height: 38px !important;
      }
      body.auth-page .auth-copy {
        font-size: 10.5px !important;
        line-height: 1.3 !important;
      }
      body.auth-page .auth-divider {
        margin: 10px 0 7px !important;
      }
      body.auth-page .auth-social-stack {
        gap: 7px !important;
      }
      body.auth-page .auth-footer {
        margin-top: 10px !important;
      }
    }
  `;
  document.head.appendChild(style);
}

function hasFirebaseConfig() {
  return Boolean(
    firebaseConfig.apiKey &&
    firebaseConfig.authDomain &&
    firebaseConfig.projectId &&
    firebaseConfig.appId
  );
}

function setAlert(type, message) {
  if (!alertBox) return;
  alertBox.classList.remove(
    "hidden",
    "border-error/30",
    "bg-error-container/40",
    "text-on-error-container",
    "border-primary/20",
    "bg-surface-container-low",
    "text-on-surface"
  );

  if (type === "error") {
    alertBox.classList.add("border-error/30", "bg-error-container/40", "text-on-error-container");
  } else {
    alertBox.classList.add("border-primary/20", "bg-surface-container-low", "text-on-surface");
  }

  alertBox.textContent = message;
}

function clearAlert() {
  if (!alertBox) return;
  alertBox.textContent = "";
  alertBox.classList.add("hidden");
}

function setLoading(isLoading, label = "Processing...") {
  const controls = [submitButton, googleButton, appleButton].filter(Boolean);
  controls.forEach((control) => {
    control.disabled = isLoading;
    control.classList.toggle("opacity-60", isLoading);
    control.classList.toggle("cursor-not-allowed", isLoading);
  });

  if (submitButton) {
    if (isLoading) {
      submitButton.dataset.originalLabel = submitButton.textContent.trim();
      submitButton.textContent = label;
    } else if (submitButton.dataset.originalLabel) {
      submitButton.textContent = submitButton.dataset.originalLabel;
    }
  }
}

function humanizeFirebaseError(error) {
  const code = error?.code || "";
  const messages = {
    "auth/email-already-in-use": "This email is already registered. Please login instead.",
    "auth/invalid-email": "Please enter a valid email address.",
    "auth/invalid-credential": "Invalid email or password. Please try again.",
    "auth/user-not-found": "No account was found for this email.",
    "auth/wrong-password": "Invalid email or password. Please try again.",
    "auth/weak-password": "Password is too weak. Use at least 8 characters.",
    "auth/popup-closed-by-user": "The sign-in popup was closed before completion.",
    "auth/account-exists-with-different-credential": "This email already uses a different sign-in method.",
    "auth/network-request-failed": "Network error. Please check your connection and try again.",
  };

  return messages[code] || error?.message || "Authentication failed. Please try again.";
}

async function syncBackendSession(user) {
  const idToken = await user.getIdToken(true);
  const response = await fetch("/auth/firebase/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({ id_token: idToken, next: nextUrl }),
  });

  let payload = {};
  try {
    payload = await response.json();
  } catch (_) {
    payload = {};
  }

  if (!response.ok) {
    throw new Error(payload.detail || "Unable to create Bro Dewata user session.");
  }

  window.location.href = payload.redirect_to || nextUrl || "/";
}

async function syncGoogleTokenSession(credentialToken) {
  const response = await fetch("/api/auth/verify-token", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({ credential: credentialToken, next: nextUrl }),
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

function isGoogleFedCmSupported() {
  return Boolean("IdentityCredential" in window && navigator.credentials?.get);
}

async function loadGoogleFedCmConfig() {
  const globalClientId = window.BRO_DEWATA_GOOGLE_CLIENT_ID || "";
  const globalConfigURL = window.BRO_DEWATA_GOOGLE_FEDCM_CONFIG_URL || "";

  if (globalClientId) {
    return {
      available: true,
      clientId: globalClientId,
      configURL: globalConfigURL || "https://accounts.google.com/gsi/fedcm.json",
    };
  }

  if (!googleFedCmConfigPromise) {
    googleFedCmConfigPromise = fetch("/api/auth/google-config", {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    })
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null);
  }

  const config = await googleFedCmConfigPromise;
  if (!config?.available || !config?.clientId) {
    return { available: false };
  }

  return {
    available: true,
    clientId: config.clientId,
    configURL: config.configURL || "https://accounts.google.com/gsi/fedcm.json",
  };
}

async function tryGoogleFedCmSignIn() {
  if (!isGoogleFedCmSupported()) {
    return false;
  }

  const config = await loadGoogleFedCmConfig();
  if (!config.available) {
    return false;
  }

  setLoading(true, "Opening...");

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
      return false;
    }

    await syncGoogleTokenSession(credential.token);
    return true;
  } catch (error) {
    if (error?.name === "NotAllowedError" || error?.name === "AbortError") {
      return false;
    }
    throw error;
  } finally {
    setLoading(false);
  }
}

function initializeFirebase() {
  if (!hasFirebaseConfig()) {
    setAlert(
      "error",
      "Firebase web config is not ready. Email/password and Apple login are temporarily unavailable."
    );
    [submitButton, appleButton].filter(Boolean).forEach((button) => {
      button.disabled = true;
      button.classList.add("opacity-60", "cursor-not-allowed");
    });
    return;
  }

  try {
    const app = initializeApp(firebaseConfig);
    auth = getAuth(app);
  } catch (error) {
    setAlert("error", error.message || "Firebase failed to initialize.");
  }
}

function setupPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach((button) => {
    button.addEventListener("click", () => {
      const targetId = button.getAttribute("data-target");
      const input = document.getElementById(targetId);
      const icon = button.querySelector(".material-symbols-outlined");
      if (!input) return;

      const nextType = input.type === "password" ? "text" : "password";
      input.type = nextType;
      if (icon) icon.textContent = nextType === "password" ? "visibility" : "visibility_off";
    });
  });
}

async function handleEmailPasswordSubmit(event) {
  event.preventDefault();
  if (!auth) {
    setAlert("error", "Firebase Auth is not ready. Please try Google login or refresh this page.");
    return;
  }

  clearAlert();
  const mode = form?.dataset.authMode;
  const email = document.getElementById("auth-email")?.value?.trim();
  const password = document.getElementById("auth-password")?.value || "";
  const name = document.getElementById("auth-name")?.value?.trim();
  const confirmPassword = document.getElementById("auth-confirm-password")?.value || "";

  if (!email) {
    setAlert("error", "Please enter your email address.");
    return;
  }

  try {
    if (mode === "forgot-password") {
      setLoading(true, "Sending...");
      await sendPasswordResetEmail(auth, email);
      setAlert("success", "Password reset link has been sent. Please check your inbox.");
      form.reset();
      return;
    }

    if (!password) {
      setAlert("error", "Please enter your password.");
      return;
    }

    setLoading(true, mode === "register" ? "Creating..." : "Logging in...");

    if (mode === "register") {
      if (!name) {
        throw new Error("Please enter your full name.");
      }
      if (password.length < 8) {
        throw new Error("Password must be at least 8 characters.");
      }
      if (password !== confirmPassword) {
        throw new Error("Password confirmation does not match.");
      }

      const credential = await createUserWithEmailAndPassword(auth, email, password);
      await updateProfile(credential.user, { displayName: name });
      await sendEmailVerification(credential.user);
      await syncBackendSession(credential.user);
      return;
    }

    const credential = await signInWithEmailAndPassword(auth, email, password);
    await syncBackendSession(credential.user);
  } catch (error) {
    setAlert("error", humanizeFirebaseError(error));
  } finally {
    setLoading(false);
  }
}

async function handleProviderSignIn(providerType) {
  if (!auth) {
    setAlert("error", "Firebase Auth is not ready. Please refresh this page and try again.");
    return;
  }

  clearAlert();
  setLoading(true, "Opening...");

  try {
    const provider = providerType === "apple"
      ? new OAuthProvider("apple.com")
      : new GoogleAuthProvider();

    if (providerType === "apple") {
      provider.addScope("email");
      provider.addScope("name");
    }

    const credential = await signInWithPopup(auth, provider);
    await syncBackendSession(credential.user);
  } catch (error) {
    setAlert("error", humanizeFirebaseError(error));
  } finally {
    setLoading(false);
  }
}

injectCompactMobileAuthStyles();
initializeFirebase();
setupPasswordToggles();

if (form) {
  form.addEventListener("submit", handleEmailPasswordSubmit);
}

if (googleButton) {
  googleButton.addEventListener("click", async () => {
    clearAlert();
    try {
      const handledByFedCm = await tryGoogleFedCmSignIn();
      if (handledByFedCm) return;
      await handleProviderSignIn("google");
    } catch (error) {
      setAlert("error", humanizeFirebaseError(error));
      setLoading(false);
    }
  });
}

if (appleButton) {
  appleButton.addEventListener("click", () => handleProviderSignIn("apple"));
}
