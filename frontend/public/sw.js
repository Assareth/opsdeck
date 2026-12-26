/* OpsDeck Service Worker — Static shell only.
 * Security guarantee: NEVER caches API responses, WebSockets, credentials,
 * auth sessions, SSH terminals, or non-GET requests.
 */

const CACHE_VERSION = "opsdeck-static-v1";
const STATIC_PRECACHE = [
  "/manifest.webmanifest",
  "/icon.svg",
  "/icon-192.png",
  "/icon-512.png",
  "/icon-maskable-512.png",
  "/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_VERSION)
      .then((cache) => cache.addAll(STATIC_PRECACHE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith("opsdeck-static-") && k !== CACHE_VERSION)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

self.addEventListener("fetch", (event) => {
  const { request } = event;

  // Never intercept non-GET requests
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  // Only handle same-origin requests
  if (url.origin !== self.location.origin) return;

  // NEVER cache API calls, WebSockets, or auth/sensitive endpoints
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname === "/api" ||
    url.pathname.startsWith("/ws/") ||
    url.pathname === "/sw.js"
  ) {
    return;
  }

  // Navigation requests (HTML shell): ALWAYS network-first so updates apply immediately
  if (request.mode === "navigate" || url.pathname === "/" || url.pathname === "/index.html") {
    event.respondWith(
      fetch(request, { cache: "no-store" }).catch(
        () =>
          new Response(
            '<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#07080d"><title>OpsDeck — Offline</title><style>body{margin:0;min-height:100dvh;display:flex;align-items:center;justify-content:center;background:#07080d;color:#f4f4f5;font-family:system-ui,sans-serif;padding:24px;text-align:center}.card{max-width:340px;padding:28px;border-radius:24px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14)}h1{font-size:18px;margin:0 0 8px}p{font-size:13px;color:#a1a1aa;margin:0 0 20px;line-height:1.5}button{border:0;border-radius:999px;padding:12px 22px;font-weight:600;background:#f4f4f5;color:#09090b;font-size:14px;cursor:pointer}</style></head><body><div class="card"><h1>OpsDeck non raggiungibile</h1><p>Verifica la connessione alla rete locale o Tailscale e riprova.</p><button onclick="location.reload()">Riprova</button></div></body></html>',
            {
              status: 503,
              headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
            }
          )
      )
    );
    return;
  }

  // Only cache immutable hashed Vite assets (/assets/*) and static PWA icons/manifest
  const isImmutableAsset = url.pathname.startsWith("/assets/");
  const isStaticIconOrManifest = STATIC_PRECACHE.includes(url.pathname);

  if (isImmutableAsset || isStaticIconOrManifest) {
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) return cached;
        return fetch(request).then((response) => {
          if (response && response.ok && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE_VERSION).then((cache) => cache.put(request, copy));
          }
          return response;
        });
      })
    );
  }
});
