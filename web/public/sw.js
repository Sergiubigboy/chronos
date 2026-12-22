// Offline shell. Pages: the network first, the last good one when the Pi can't be reached. Built files have their
// hash in the name, so a cached one is always right. The API is never cached.
const CACHE = "kairo-v4";
const KEEP = 40; // built files remembered; older builds drop off the end

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/", "/manifest.webmanifest"])));
  self.skipWaiting();
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

async function page(req, url) {
  const cache = await caches.open(CACHE);
  const known = url.pathname === "/voce" ? req : "/"; // every other page is the same app
  try {
    const r = await fetch(req, { signal: AbortSignal.timeout(5000) });
    if (r.ok && !r.redirected) cache.put(known, r.clone());
    return r;
  } catch (err) {
    const old = await cache.match(known);
    if (old) return old;
    throw err;
  }
}

async function file(req) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(req);
  if (hit) return hit;
  const r = await fetch(req);
  if (r.ok) {
    await cache.put(req, r.clone());
    const built = (await cache.keys()).filter((k) => new URL(k.url).pathname.startsWith("/assets/"));
    await Promise.all(built.slice(0, Math.max(0, built.length - KEEP)).map((k) => cache.delete(k)));
  }
  return r;
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (e.request.mode === "navigate" && !url.pathname.startsWith("/confirm/") && !url.pathname.startsWith("/api/")) e.respondWith(page(e.request, url));
  else if (url.pathname.startsWith("/assets/") || url.pathname.startsWith("/icons/")) e.respondWith(file(e.request));
});
