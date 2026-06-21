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

function injectCompactMobileAuthStyles() {
  if (document.getElementById("auth-mobile-compact-style")) return;

  const style = document.createElement("style");
  style.id = "auth-mobile-compact-style";
  style.textContent = `
    @media (max-width: 900px) {
      body.auth-page .auth-shell {
        min-height: 100svh !important;
        background-position: center top !important;
      }
      body.auth-page .auth-mobile-header {
        padding: 20px 20px 0 !important;
      }
      body.auth-page .auth-mobile-brand {
        font-size: 28px !important;
      }
      body.auth-page .auth-main {
        min-height: calc(100svh - 56px) !important;
        align-items: flex-start !important;
        padding: 82px 18px 24px !important;
      }
      body.auth-page .auth-card {
        max-width: 430px !important;
        margin: 0 auto !important;
        padding: 24px 24px 22px !important;
        border-radius: 24px !important;
        box-shadow: 0 18px 46px rgba(17, 24, 39, 0.12) !important;
      }
      body.auth-page .auth-heading {
        margin-bottom: 18px !important;
      }
      body.auth-page .auth-eyebrow {
        margin-bottom: 10px !important;
        font-size: 11px !important;
        letter-spacing: 0.16em !important;
      }
      body.auth-page .auth-title {
        margin-bottom: 8px !important;
        font-size: 36px !important;
        line-height: 1.08 !important;
      }
      body.auth-page .auth-subtitle {
        font-size: 14px !important;
        line-height: 1.45 !important;
      }
      body.auth-page .auth-form {
        gap: 10px !important;
      }
      body.auth-page .auth-input {
        height: 46px !important;
        border-radius: 16px !important;
        padding-left: 46px !important;
        font-size: 14px !important;
      }
      body.auth-page .auth-field-icon {
        left: 16px !important;
        font-size: 21px !important;
      }
      body.auth-page .auth-password-toggle {
        right: 9px !important;
        width: 34px !important;
        height: 34px !important;
      }
      body.auth-page .auth-password-toggle .material-symbols-outlined {
        font-size: 21px !important;
      }
      body.auth-page .auth-copy {
        font-size: 12px !important;
        line-height: 1.42 !important;
        margin: 1px 0 2px !important;
      }
      body.auth-page .auth-row {
        margin: 0 !important;
      }
      body.auth-page .auth-check,
      body.auth-page .auth-link {
        font-size: 12px !important;
      }
      body.auth-page .auth-check input {
        width: 18px !important;
        height: 18px !important;
      }
      body.auth-page #auth-submit,
      body.auth-page .auth-primary-button {
        height: 46px !important;
        font-size: 13px !important;
        letter-spacing: 0.11em !important;
        box-shadow: 0 10px 22px rgba(0, 110, 46, 0.22) !important;
      }
      body.auth-page .auth-divider {
        margin: 16px 0 10px !important;
        gap: 10px !important;
        font-size: 10px !important;
      }
      body.auth-page .auth-social-stack {
        gap: 9px !important;
      }
      body.auth-page .auth-social-button {
        height: 46px !important;
        font-size: 13px !important;
        gap: 10px !important;
      }
      body.auth-page .auth-social-button svg {
        width: 20px !important;
        height: 20px !important;
      }
      body.auth-page .auth-footer {
        margin-top: 16px !important;
        font-size: 13px !important;
      }
    }

    @media (max-width: 430px) {
      body.auth-page .auth-main {
        padding: 74px 14px 20px !important;
      }
      body.auth-page .auth-card {
        padding: 22px 20px 20px !important;
        border-radius: 22px !important;
      }
      body.auth-page .auth-title {
        font-size: 33px !important;
      }
      body.auth-page .auth-subtitle {
        font-size: 13px !important;
      }
      body.auth-page .auth-input,
      body.auth-page #auth-submit,
      body.auth-page .auth-primary-button,
      body.auth-page .auth-social-button {
        height: 44px !important;
      }
      body.auth-page .auth-form {
        gap: 9px !important;
      }
      body.auth-page .auth-divider {
        margin: 14px 0 9px !important;
      }
      body.auth-page .auth-footer {
        margin-top: 14px !important;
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

function initializeFirebase() {
  if (!hasFirebaseConfig()) {
    setAlert(
      "error",
      "Firebase web config is not ready. Please set FIREBASE_WEB_API_KEY, FIREBASE_AUTH_DOMAIN, FIREBASE_PROJECT_ID, and FIREBASE_APP_ID."
    );
    [submitButton, googleButton, appleButton].filter(Boolean).forEach((button) => {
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
  if (!auth) return;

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
  if (!auth) return;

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
  googleButton.addEventListener("click", () => handleProviderSignIn("google"));
}

if (appleButton) {
  appleButton.addEventListener("click", () => handleProviderSignIn("apple"));
}
