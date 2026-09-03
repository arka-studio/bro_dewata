/**
 * Bro Dewata - PWA Service Worker Registration & App Install Controller
 */
(function () {
  let deferredPrompt = null;

  // 1. Register Service Worker
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker
        .register("/sw.js")
        .then((reg) => {
          console.log("[PWA] ServiceWorker registered with scope:", reg.scope);
        })
        .catch((err) => {
          console.warn("[PWA] ServiceWorker registration failed:", err);
        });
    });
  }

  // 2. Add to Home Screen (A2HS) Controller
  window.addEventListener("beforeinstallprompt", (e) => {
    // Prevent standard mini-infobar from appearing on mobile
    e.preventDefault();
    deferredPrompt = e;

    // Check if user dismissed previously in the last 7 days
    const lastDismissed = localStorage.getItem("bd_pwa_dismissed_at");
    if (lastDismissed && Date.now() - parseInt(lastDismissed, 10) < 7 * 24 * 60 * 60 * 1000) {
      return;
    }

    // Show custom install banner
    const banner = document.getElementById("bd-pwa-banner");
    if (banner) {
      banner.classList.add("show");
    }
  });

  // Check if app is installed
  window.addEventListener("appinstalled", () => {
    console.log("[PWA] App successfully installed!");
    deferredPrompt = null;
    const banner = document.getElementById("bd-pwa-banner");
    if (banner) {
      banner.classList.remove("show");
    }
  });

  // Global functions exposed to window
  window.triggerPWAInstall = async function () {
    const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) && !window.MSStream;
    const isStandalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;

    if (isStandalone) {
      alert("Bro Dewata is already installed on your home screen!");
      return;
    }

    if (deferredPrompt) {
      deferredPrompt.prompt();
      const { outcome } = await deferredPrompt.userChoice;
      console.log("[PWA] User choice:", outcome);
      deferredPrompt = null;
      const banner = document.getElementById("bd-pwa-banner");
      if (banner) banner.classList.remove("show");
    } else if (isIOS) {
      if (window.openBottomSheet) {
        window.openBottomSheet("bd-ios-install-sheet");
      } else {
        alert("To install Bro Dewata on iOS:\n1. Tap the Share button in Safari.\n2. Select 'Add to Home Screen'.");
      }
    } else {
      alert("To install Bro Dewata:\nTap the browser menu (⋮) and select 'Install app' or 'Add to Home screen'.");
    }
  };

  window.dismissPWABanner = function () {
    const banner = document.getElementById("bd-pwa-banner");
    if (banner) {
      banner.classList.remove("show");
    }
    localStorage.setItem("bd_pwa_dismissed_at", Date.now().toString());
  };
})();
