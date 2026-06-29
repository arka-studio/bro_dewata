import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.5/firebase-app.js";
import {
  getAuth,
  createUserWithEmailAndPassword,
  signInWithEmailAndPassword,
  signInWithPopup,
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
let googleConfigPromise = null;
let googleScriptPromise = null;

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

function setLoading(isLoading, label = "Processing...") {
  [submitButton, googleButton, appleButton].filter(Boolean).forEach((control) => {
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

function hasFirebaseConfig() {
  return Boolean(
    firebaseConfig.apiKey &&
    firebaseConfig.authDomain &&
    firebaseConfig.projectId &&
    firebaseConfig.appId
  );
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

async function syncFirebaseBackendSession(user) {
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

async function syncGoogleBackendSession(googleCredential) {
  const response = await fetch("/api/auth/verify-token", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({ credential: googleCredential, next: nextUrl }),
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

async function loadGoogleConfig() {
  if (window.BRO_DEWATA_GOOGLE_CLIENT_ID) {
    return { available: true, clientId: window.BRO_DEWATA_GOOGLE_CLIENT_ID };
  }

  if (!googleConfigPromise) {
    googleConfigPromise = fetch("/api/auth/google-config", {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    })
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null);
  }

  const config = await googleConfigPromise;
  if (!config?.available || !config?.clientId) {
    return { available: false };
  }
  return { available: true, clientId: config.clientId };
}

function loadGoogleIdentityScript() {
  if (window.google?.accounts?.id) return Promise.resolve();
  if (googleScriptPromise) return googleScriptPromise;

  googleScriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector('script[src="https://accounts.google.com/gsi/client"]');
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => reject(new Error("Google Identity script failed to load.")), { once: true });
      return;
    }

    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Google Identity script failed to load."));
    document.head.appendChild(script);
  });

  return googleScriptPromise;
}

function ensureGoogleButtonContainer() {
  if (!googleButton) return null;
  let container = document.getElementById("google-gis-button-container");
  if (container) return container;

  container = document.createElement("div");
  container.id = "google-gis-button-container";
  container.style.width = "100%";
  container.style.display = "none";
  googleButton.insertAdjacentElement("afterend", container);
  return container;
}

async function setupGoogleIdentityButton() {
  if (!googleButton) return;

  const config = await loadGoogleConfig();
  if (!config.available) {
    googleButton.addEventListener("click", (event) => {
      event.preventDefault();
      setAlert("error", "Google login is not configured yet. Please check GOOGLE_OAUTH_CLIENT_ID on the server.");
    });
    return;
  }

  await loadGoogleIdentityScript();

  window.google.accounts.id.initialize({
    client_id: config.clientId,
    callback: async (response) => {
      clearAlert();
      if (!response?.credential) {
        setAlert("error", "Google did not return an identity token.");
        return;
      }
      try {
        setLoading(true, "Logging in...");
        await syncGoogleBackendSession(response.credential);
      } catch (error) {
        setAlert("error", error?.message || "Unable to create Google session.");
      } finally {
        setLoading(false);
      }
    },
    ux_mode: "popup",
    use_fedcm_for_button: true,
    button_auto_select: false,
  });

  const container = ensureGoogleButtonContainer();
  if (!container) return;

  googleButton.style.display = "none";
  container.style.display = "block";
  container.innerHTML = "";

  window.google.accounts.id.renderButton(container, {
    type: "standard",
    theme: "outline",
    size: "large",
    text: "continue_with",
    shape: "pill",
    logo_alignment: "left",
    width: Math.min(container.parentElement?.clientWidth || 400, 400),
  });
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

async function handleEmailPasswordSubmit(event) {
  event.preventDefault();
  if (!auth) {
    setAlert("error", "Firebase Auth is not ready. Please refresh this page and try again.");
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
      if (!name) throw new Error("Please enter your full name.");
      if (password.length < 8) throw new Error("Password must be at least 8 characters.");
      if (password !== confirmPassword) throw new Error("Password confirmation does not match.");

      const credential = await createUserWithEmailAndPassword(auth, email, password);
      await updateProfile(credential.user, { displayName: name });
      await sendEmailVerification(credential.user);
      await syncFirebaseBackendSession(credential.user);
      return;
    }

    const credential = await signInWithEmailAndPassword(auth, email, password);
    await syncFirebaseBackendSession(credential.user);
  } catch (error) {
    setAlert("error", humanizeFirebaseError(error));
  } finally {
    setLoading(false);
  }
}

async function handleAppleSignIn() {
  if (!auth) {
    setAlert("error", "Firebase Auth is not ready. Please refresh this page and try again.");
    return;
  }

  clearAlert();
  setLoading(true, "Opening...");

  try {
    const provider = new OAuthProvider("apple.com");
    provider.addScope("email");
    provider.addScope("name");

    const credential = await signInWithPopup(auth, provider);
    await syncFirebaseBackendSession(credential.user);
  } catch (error) {
    setAlert("error", humanizeFirebaseError(error));
  } finally {
    setLoading(false);
  }
}

initializeFirebase();
setupPasswordToggles();
setupGoogleIdentityButton().catch((error) => {
  if (googleButton) {
    googleButton.style.display = "inline-flex";
    googleButton.addEventListener("click", (event) => {
      event.preventDefault();
      setAlert("error", error?.message || "Google login failed to initialize.");
    });
  }
});

if (form) {
  form.addEventListener("submit", handleEmailPasswordSubmit);
}

if (appleButton) {
  appleButton.addEventListener("click", handleAppleSignIn);
}
