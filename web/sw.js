const cacheName = "krikbuzz-v3";
const shell = [
  "/",
  "/app.js",
  "/stats.js",
  "/charts.js",
  "/style.css",
  "/icon.svg",
  "/stadium.svg",
  "/manifest.webmanifest",
];
self.addEventListener("install", (e) =>
  e.waitUntil(caches.open(cacheName).then((c) => c.addAll(shell))),
);
self.addEventListener("activate", (e) =>
  e.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== cacheName).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  ),
);
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin === location.origin && shell.includes(url.pathname)) {
    e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
  }
});
