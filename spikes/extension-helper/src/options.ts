import { apiBase, getConfig, originPattern, type Config } from "./config";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const fields = ["workerUrl", "token", "userId", "deviceId"] as const;

void getConfig().then((c) => {
  if (c) for (const k of fields) $<HTMLInputElement>(k).value = c[k];
});

$<HTMLFormElement>("f").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const msg = $("msg");
  const cfg = Object.fromEntries(fields.map((k) => [k, $<HTMLInputElement>(k).value.trim()])) as unknown as Config;
  // Optional host permission, requested for the Worker's origin only (this click is the user gesture).
  const ok = await chrome.permissions.request({ origins: [originPattern(cfg.workerUrl)] });
  if (!ok) {
    msg.textContent = "Permission for the Worker origin was not granted.";
    return;
  }
  await chrome.storage.local.set({ config: cfg });
  const r = await fetch(`${apiBase(cfg)}/devices`, {
    method: "POST",
    headers: { authorization: `Bearer ${cfg.token}`, "content-type": "application/json" },
    body: JSON.stringify({ deviceId: cfg.deviceId, platform: "chrome-extension", role: "helper" }),
  });
  msg.textContent = r.ok ? "Saved; device registered." : `Saved; device registration failed (${r.status}).`;
});
