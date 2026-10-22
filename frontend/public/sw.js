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
  // The backend already puts the whole intent in `url` — the end-of-slot
  // check-ins carry `action=resolve`, which opens the Planner resolution sheet
  // (#209). Only the OS action buttons on the lead/start reminders add an
  // `action` of their own; a plain tap must pass the backend URL through
  // untouched.
  const baseUrl = event.notification.data?.url || "/";
  const url = event.action
    ? `${baseUrl}${baseUrl.includes("?") ? "&" : "?"}action=${event.action}`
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
