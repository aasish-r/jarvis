// Vanilla-TS popup UI. Two states:
//   1. Disconnected — show jarvis_url + pairing code + device name inputs.
//   2. Connected — show status + Flush now + Disconnect.

import { exchange, getConfig, ApiError } from "./src/api";
import {
  DEFAULT_JARVIS_URL,
  clearConnection,
  getStoredConfig,
  setConnection,
  setRemoteConfig,
} from "./src/storage";

type Msg = { type: "FLUSH_NOW" } | { type: "REFRESH_CONFIG" };

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Partial<Record<string, string>> = {},
  children: (Node | string)[] = [],
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) {
      // crude inline event support, not used; kept off to avoid casting weirdness.
      node.setAttribute(k, v);
    } else node.setAttribute(k, v);
  }
  for (const c of children) {
    if (typeof c === "string") node.appendChild(document.createTextNode(c));
    else node.appendChild(c);
  }
  return node;
}

function defaultDeviceName(): string {
  const platform =
    (navigator.platform || "").toLowerCase().includes("mac")
      ? "Mac"
      : (navigator.platform || "").toLowerCase().includes("win")
        ? "Windows"
        : "this computer";
  return `Chrome on ${platform}`;
}

function relativeTime(iso: string | null): string {
  if (!iso) return "never";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "never";
  const diffMs = Date.now() - then;
  const sec = Math.round(diffMs / 1000);
  if (sec < 5) return "just now";
  if (sec < 60) return `${sec}s ago`;
  const min = Math.round(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr}h ago`;
  const day = Math.round(hr / 24);
  return `${day}d ago`;
}

async function send(msg: Msg): Promise<unknown> {
  return chrome.runtime.sendMessage(msg);
}

const root = document.getElementById("content")!;

function setError(message: string) {
  const existing = root.querySelector(".error");
  existing?.remove();
  const node = el("p", { class: "error" }, [message]);
  root.prepend(node);
}

function clearError() {
  root.querySelector(".error")?.remove();
}

async function renderDisconnected() {
  root.innerHTML = "";

  const urlInput = el("input", {
    type: "url",
    id: "jarvis-url",
    value: DEFAULT_JARVIS_URL,
    placeholder: "http://localhost:8000",
  }) as HTMLInputElement;
  const codeInput = el("input", {
    type: "text",
    id: "code",
    placeholder: "ABC123",
    maxlength: "12",
    autocomplete: "off",
    spellcheck: "false",
    class: "code-uppercase",
  }) as HTMLInputElement;
  const nameInput = el("input", {
    type: "text",
    id: "device-name",
    value: defaultDeviceName(),
    placeholder: "Chrome on this Mac",
  }) as HTMLInputElement;

  const connectBtn = el("button", { type: "button" }, [
    "Connect",
  ]) as HTMLButtonElement;

  connectBtn.addEventListener("click", async () => {
    clearError();
    const jarvisUrl = urlInput.value.trim().replace(/\/+$/, "");
    const code = codeInput.value.trim();
    const deviceName = nameInput.value.trim() || defaultDeviceName();
    if (!jarvisUrl) {
      setError("Jarvis URL is required");
      return;
    }
    if (!code) {
      setError("Pairing code is required");
      return;
    }
    connectBtn.disabled = true;
    connectBtn.textContent = "Connecting…";
    try {
      const res = await exchange(jarvisUrl, code, deviceName);
      await setConnection(jarvisUrl, res.device_id, res.token);
      // Pull initial config so the background SW knows the allowlist.
      try {
        const cfg = await getConfig();
        await setRemoteConfig({
          allowlist: cfg.tracked_domains,
          flushIntervalSeconds: cfg.flush_interval_seconds,
          captureTitles: cfg.capture_titles,
          captureIncognito: cfg.capture_incognito,
        });
        await send({ type: "REFRESH_CONFIG" });
      } catch (e) {
        console.warn("Initial config fetch failed", e);
      }
      await render();
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.status === 410) {
          setError("This pairing code has expired or already been used.");
        } else if (e.status === 0) {
          setError(`Could not reach Jarvis at ${jarvisUrl}`);
        } else {
          setError(`Connect failed (${e.status}): ${e.body || "unknown"}`);
        }
      } else {
        setError(`Connect failed: ${(e as Error).message}`);
      }
      connectBtn.disabled = false;
      connectBtn.textContent = "Connect";
    }
  });

  root.appendChild(
    el("p", { class: "muted" }, [
      "Connect this browser to Jarvis. Generate a pairing code in Settings → Browser Extension.",
    ]),
  );

  root.appendChild(
    el("label", {}, [
      "Jarvis URL",
      urlInput,
    ]),
  );
  root.appendChild(
    el("label", {}, [
      "Pairing code",
      codeInput,
    ]),
  );
  root.appendChild(
    el("label", {}, [
      "Device name",
      nameInput,
    ]),
  );
  root.appendChild(connectBtn);

  root.appendChild(el("div", { class: "divider" }, []));

  const settingsLink = el(
    "button",
    { type: "button", class: "secondary settings-link" },
    ["Settings ↗"],
  ) as HTMLButtonElement;
  settingsLink.addEventListener("click", () => {
    chrome.runtime.openOptionsPage();
  });
  root.appendChild(settingsLink);
}

async function renderConnected() {
  root.innerHTML = "";
  const cfg = await getStoredConfig();

  root.appendChild(
    el("p", { class: "muted" }, [
      "Connected to ",
      el("strong", {}, [cfg.jarvisUrl ?? "?"]),
    ]),
  );

  const stats = el("div", {}, []);
  stats.appendChild(
    el("div", { class: "stat" }, [
      el("span", {}, ["Last flush"]),
      el("strong", {}, [relativeTime(cfg.lastFlushAt)]),
    ]),
  );
  stats.appendChild(
    el("div", { class: "stat" }, [
      el("span", {}, ["Queued events"]),
      el("strong", {}, [String(cfg.queuedCount)]),
    ]),
  );
  stats.appendChild(
    el("div", { class: "stat" }, [
      el("span", {}, ["Tracked domains"]),
      el("strong", {}, [String(cfg.allowlist.length)]),
    ]),
  );
  stats.appendChild(
    el("div", { class: "stat" }, [
      el("span", {}, ["Flush interval"]),
      el("strong", {}, [`${Math.round(cfg.flushIntervalSeconds / 60)} min`]),
    ]),
  );
  root.appendChild(stats);

  root.appendChild(el("div", { class: "divider" }, []));

  const flushBtn = el("button", { type: "button" }, [
    "Flush now",
  ]) as HTMLButtonElement;
  flushBtn.addEventListener("click", async () => {
    flushBtn.disabled = true;
    flushBtn.textContent = "Flushing…";
    try {
      await send({ type: "FLUSH_NOW" });
      // Brief pause so the SW can update storage.
      await new Promise((r) => setTimeout(r, 300));
      await render();
    } catch (e) {
      setError(`Flush failed: ${(e as Error).message}`);
      flushBtn.disabled = false;
      flushBtn.textContent = "Flush now";
    }
  });

  const refreshBtn = el(
    "button",
    { type: "button", class: "secondary" },
    ["Refresh config"],
  ) as HTMLButtonElement;
  refreshBtn.addEventListener("click", async () => {
    refreshBtn.disabled = true;
    refreshBtn.textContent = "Refreshing…";
    try {
      await send({ type: "REFRESH_CONFIG" });
      await new Promise((r) => setTimeout(r, 300));
      await render();
    } catch (e) {
      setError(`Refresh failed: ${(e as Error).message}`);
      refreshBtn.disabled = false;
      refreshBtn.textContent = "Refresh config";
    }
  });

  const disconnectBtn = el(
    "button",
    { type: "button", class: "danger" },
    ["Disconnect"],
  ) as HTMLButtonElement;
  disconnectBtn.addEventListener("click", async () => {
    if (!confirm("Disconnect this browser from Jarvis?")) return;
    await clearConnection();
    await render();
  });

  const stack = el("div", { class: "button-stack" }, [
    flushBtn,
    refreshBtn,
    disconnectBtn,
  ]);
  root.appendChild(stack);

  root.appendChild(el("div", { class: "divider" }, []));

  const settingsLink = el(
    "button",
    { type: "button", class: "secondary settings-link" },
    ["Settings ↗"],
  ) as HTMLButtonElement;
  settingsLink.addEventListener("click", () => {
    chrome.runtime.openOptionsPage();
  });
  root.appendChild(settingsLink);
}

async function render() {
  const cfg = await getStoredConfig();
  if (cfg.deviceToken && cfg.jarvisUrl) {
    await renderConnected();
  } else {
    await renderDisconnected();
  }
}

void render();
