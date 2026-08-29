self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let data = { title: "Jarvis", body: "", url: "/" };
  try {
    if (event.data) {
      data = { ...data, ...event.data.json() };
    }
  } catch {
    if (event.data) {
      data.body = event.data.text();
    }
  }

  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      data: { url: data.url || "/", kind: data.kind },
      actions:
        data.kind === "slot_lead" || data.kind === "slot_start"
          ? [
              { action: "snooze", title: "Snooze" },
              { action: "cancel", title: "Cancel" },
            ]
          : [],
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const baseUrl = event.notification.data?.url || "/";
  const action = event.action ||
    (event.notification.data?.kind === "focus_checkin" ? "checkin" : "");
  const url = action
    ? `${baseUrl}${baseUrl.includes("?") ? "&" : "?"}action=${action}`
    : baseUrl;
  event.waitUntil(
    (async () => {
      const clients = await self.clients.matchAll({
        type: "window",
        includeUncontrolled: true,
      });
      for (const client of clients) {
        if (client.url.includes(url) && "focus" in client) {
          return client.focus();
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(url);
      }
      return undefined;
    })(),
  );
});
