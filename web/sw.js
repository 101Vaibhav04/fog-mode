/* Fog Mode service worker: the app works with a patchy connection (think: a train in fog).
   - App shell: served from cache, refreshed in the background.
   - GET /api/*: network first; if the network fails, the last saved copy, marked offline. */
"use strict";

const VERSION = "fogmode-v15"; // bump when the app shell changes
const SHELL = ["./", "index.html", "theme.js", "app.js", "style.css", "compare.html", "compare.js", "share.html", "share.js",
               "manifest.webmanifest", "icon-192.png", "icon-512.png", "icons.svg", "logo.svg",
               "fonts/barlow-400.woff2", "fonts/barlow-500.woff2", "fonts/barlow-600.woff2", "fonts/barlow-condensed-600.woff2",
               "fonts/barlow-condensed-700.woff2", "fonts/jetbrains-mono-500.woff2", "fonts/jetbrains-mono-700.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL).catch(() => undefined)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

async function networkFirst(req) {
  const cache = await caches.open(VERSION);
  try {
    const res = await fetch(req);
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(req);
    if (!hit) throw err;
    const headers = new Headers(hit.headers);
    headers.set("X-Fogmode-Offline", hit.headers.get("Date") || "saved earlier");
    return new Response(await hit.blob(), { status: hit.status, headers });
  }
}

async function staleWhileRevalidate(req) {
  const cache = await caches.open(VERSION);
  const hit = await cache.match(req);
  const fresh = fetch(req).then((res) => { if (res.ok) cache.put(req, res.clone()); return res; }).catch(() => hit);
  return hit || fresh;
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.includes("/api/")) e.respondWith(networkFirst(req));
  else e.respondWith(staleWhileRevalidate(req));
});
