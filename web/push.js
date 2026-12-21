(() => {
  "use strict";
  const section = document.getElementById("wicketAlerts");
  const button = document.getElementById("pushToggle");
  const status = document.getElementById("pushStatus");
  const base = "/api/matches/demo/push/";
  let registration, publicKey, subscription;
  const supported = window.isSecureContext && "serviceWorker" in navigator &&
    "PushManager" in window && "Notification" in window;
  if (!supported) return;

  async function post(path, sub) {
    const r = await fetch(base + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sub.toJSON()),
    });
    if (!r.ok) throw Error("Subscription service returned HTTP " + r.status);
  }

  function bytes(key) {
    const s = key.replace(/-/g, "+").replace(/_/g, "/");
    return Uint8Array.from(atob(s.padEnd(Math.ceil(s.length / 4) * 4, "=")), c => c.charCodeAt(0));
  }

  function render() {
    button.textContent = subscription ? "Disable" : "Enable";
    button.setAttribute("aria-pressed", String(Boolean(subscription)));
    status.textContent = subscription
      ? "Wicket alerts enabled on this browser."
      : "Get a notification when a wicket falls, even with this tab closed.";
    button.disabled = false;
  }

  button.onclick = async () => {
    button.disabled = true;
    try {
      if (subscription) {
        // Unsubscribe in the browser even if our server is temporarily offline.
        const old = subscription;
        await old.unsubscribe();
        subscription = null;
        try { await post("unsubscribe", old); } catch {}
      } else {
        const permission = await Notification.requestPermission();
        if (permission !== "granted") {
          render();
          status.textContent = "Notification permission was not granted. Check browser settings.";
          return;
        }
        const sub = await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: bytes(publicKey),
        });
        try {
          await post("subscribe", sub);
          subscription = sub;
        } catch (err) {
          await sub.unsubscribe();
          throw err;
        }
      }
      render();
    } catch (err) {
      render();
      status.textContent = "Could not change wicket alerts. " + (err.message || "Try again.");
    }
  };

  async function init() {
    try {
      const config = await fetch(base + "config", { cache: "no-store" }).then(r => r.json());
      if (!config.enabled) return;
      publicKey = config.publicKey;
      section.hidden = false;
      registration = await navigator.serviceWorker.ready;
      // Restore a previously opted-in browser after reload.
      const existing = await registration.pushManager.getSubscription();
      if (existing) {
        const oldKey = existing.options.applicationServerKey;
        if (oldKey && String(new Uint8Array(oldKey)) !== String(bytes(publicKey))) {
          await existing.unsubscribe();
        } else {
          await post("subscribe", existing);
          subscription = existing;
        }
      }
      render();
    } catch {
      if (!section.hidden) {
        status.textContent = "Wicket alerts unavailable. Reload to retry.";
        button.disabled = true;
      }
    }
  }
  init();
})();
