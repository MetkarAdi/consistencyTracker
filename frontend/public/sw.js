const CACHE = "consistency-shell-v6";
const ASSETS = ["/offline.html", "/offline-store.js", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png",
  "/fonts/inter-latin-wght-normal.woff2", "/fonts/space-grotesk-latin-wght-normal.woff2"];
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith("consistency-shell-") && k !== CACHE)
    .map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", event => {
  const r = event.request, url = new URL(r.url);
  if (r.method !== "GET" || url.origin !== self.location.origin) return;
  if (r.mode === "navigate") {
    event.respondWith(fetch(r).catch(() => caches.match("/offline.html")));
  } else if (ASSETS.includes(url.pathname)) {
    event.respondWith(fetch(r).then(response => {
      if (response.ok) { const copy = response.clone(); void caches.open(CACHE).then(c => c.put(r, copy)); }
      return response;
    }).catch(() => caches.match(r)));
  } else if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(caches.match(r).then(hit => hit || fetch(r).then(response => {
      if (response.ok) { const copy = response.clone(); void caches.open(CACHE).then(c => c.put(r, copy)); }
      return response;
    })));
  }
});
