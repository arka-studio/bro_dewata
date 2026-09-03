/**
 * Bro Dewata - Service Worker Engine
 * Provides instant asset caching, offline fallback, and PWA reliability.
 */

const CACHE_NAME = "bro-dewata-v1";
const OFFLINE_URL = "/offline";

const STATIC_PRECACHE = [
  "/offline",
  "/static/css/mobile-app-ux.css?v=1",
  "/static/js/bottom_sheet.js?v=1",
  "/static/js/currency_helper.js",
  "/static/js/pwa-install.js?v=1",
  "/static/uploads/logos/logo_favicon.webp",
  "/static/uploads/logos/LOGO%20VERTIKAL.webp",
  "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap",
  "https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap"
];

// Install Event: Pre-cache essential offline shell assets
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(STATIC_PRECACHE).catch((err) => {
        console.warn("[SW] Pre-cache error:", err);
      });
    })
  );
  self.skipWaiting();
});

// Activate Event: Clean old cache versions
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.map((key) => {
          if (key !== CACHE_NAME) {
            return caches.delete(key);
          }
        })
      );
    })
  );
  self.clients.claim();
});

// Fetch Event: Strategy routing
self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);

  // Skip non-GET requests or admin/API mutation requests
  if (req.method !== "GET" || url.pathname.startsWith("/admin") || url.pathname.startsWith("/api/")) {
    return;
  }

  // Strategy 1: Static assets (Cache-first with background network refresh)
  if (
    url.pathname.startsWith("/static/") ||
    url.hostname.includes("fonts.googleapis.com") ||
    url.hostname.includes("fonts.gstatic.com")
  ) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((networkRes) => {
          if (networkRes.ok) {
            const resClone = networkRes.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, resClone));
          }
          return networkRes;
        }).catch(() => cached);
      })
    );
    return;
  }

  // Strategy 2: HTML Page Navigations (Network-first with offline fallback)
  if (req.mode === "navigate" || req.headers.get("accept")?.includes("text/html")) {
    event.respondWith(
      fetch(req).then((networkRes) => {
        if (networkRes.ok) {
          const resClone = networkRes.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, resClone));
        }
        return networkRes;
      }).catch(async () => {
        const cached = await caches.match(req);
        if (cached) return cached;
        const offlinePage = await caches.match(OFFLINE_URL);
        return offlinePage || new Response("You are currently offline.", {
          headers: { "Content-Type": "text/html" }
        });
      })
    );
  }
});
