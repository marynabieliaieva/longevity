// Сначала сеть, затем сохранённая копия: свежий выпуск виден сразу, без интернета открывается последний прочитанный.
const NAME = "longevity-v1";
const SHELL = ["./", "styles.css", "app.js", "manifest.webmanifest", "icons/icon-192.png",
  "fonts/golos-text-cyrillic-wght-normal.woff2", "fonts/golos-text-latin-wght-normal.woff2",
  "fonts/unbounded-cyrillic-wght-normal.woff2", "fonts/unbounded-latin-wght-normal.woff2",
  "data/index.json", "data/sources.json"];
self.addEventListener("install", e => e.waitUntil(caches.open(NAME).then(c => c.addAll(SHELL.map(u => new Request(u, { cache: "reload" })))).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(caches.keys()
  .then(ks => Promise.all(ks.filter(k => k.startsWith("longevity-") && k !== NAME).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  const still = /\/(fonts|icons)\//.test(u.pathname);
  e.respondWith((async () => {
    const c = await caches.open(NAME);
    const hit = () => c.match(e.request, { ignoreSearch: true });
    if (still) { const h = await hit(); if (h) return h; }
    try {
      const r = await fetch(e.request.url, { cache: "no-cache", signal: AbortSignal.timeout(8000) });
      if (r.ok) c.put(e.request, r.clone());
      return r;
    } catch (err) {
      const h = await hit() ?? (e.request.mode === "navigate" ? await c.match("./") : null);
      if (h) return h;
      throw err;
    }
  })());
});
