const cacheName = "krikbuzz-v7";
const shell = [
  "/",
  "/app.js",
  "/push.js",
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

self.addEventListener("push", (event) => {
  try {
    const data = event.data.json();
    if (!Number.isInteger(data.seq) || typeof data.title !== "string" || typeof data.body !== "string") return;
    event.waitUntil(self.registration.showNotification(data.title, {
      body: data.body,
      icon: "/icon.svg",
      tag: "wicket-" + data.seq,
    }));
  } catch {}
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const existing = windows.find(client => new URL(client.url).origin === self.location.origin);
    if (existing) return existing.focus();
    return self.clients.openWindow("/");
  })());
});
