# Jarvis Wellbeing — Chrome Extension

Manifest-V3 Chrome extension that streams attention-site engagement events to your Jarvis instance.

It captures, for an opt-in allowlist of domains only:

- `tab_opened`, `tab_focused`, `tab_blurred`, `tab_closed`
- `idle_30s` (no input for 30 s while on an allowlist tab)
- `scroll_burst` (cumulative scroll distance per ~3 s window)

Events are queued in IndexedDB and flushed in batches every 15 minutes (or on demand).

## Build + sideload

Prerequisites: Node.js 20+, Chrome 114+.

```bash
cd extension
npm install
npm run build
```

`npm run build` produces `extension/dist/` ready to load as an unpacked extension.

To install:

1. Open `chrome://extensions` in Chrome.
2. Enable **Developer mode** (top right).
3. Click **Load unpacked** and select `extension/dist/`.
4. The extension icon appears in the toolbar.

## Connect to Jarvis

1. Sign into Jarvis (locally `http://localhost:5173`, or production `https://jarvis-assist.help`).
2. Go to **Settings → Browser Extension** and click **Generate pairing code**.
3. Click the Jarvis Wellbeing extension icon. Fill in:
   - **Jarvis URL** — `http://localhost:8000` for local, or `https://jarvis-assist.help` for prod.
   - **Pairing code** — the 6-character code from Settings.
   - **Device name** — e.g. "Chrome on MacBook".
4. Click **Connect**.

Once connected the popup shows last flush time, queued event count, tracked-domain count, and a **Flush now** button (handy for development).

## Pointing at production vs. local

The popup's **Jarvis URL** field is the only thing that distinguishes local from production. After disconnecting (which clears the device token), you can re-pair against a different URL.

| Environment | URL |
|-------------|-----|
| Local dev   | `http://localhost:8000` |
| Production  | `https://jarvis-assist.help` |

## Options page

Right-click the extension icon → **Options**, or click the **Settings ↗** button at the bottom of the popup. The options page exposes one toggle:

- **Capture page titles** *(default ON)* — when OFF, the extension strips the `title` field from every queued engagement event during flush, so titles never leave this browser.

This client-side toggle is **belt-and-braces** on top of the server-side per-domain `capture_titles` flag (configured in Jarvis Settings → Browser Extension). The server-side flag is the authoritative filter — Jarvis will drop titles for any domain that has it disabled regardless of what the extension sends. The client-side toggle here lets a privacy-conscious user pre-strip titles for *all* domains before the data ever crosses the wire.

The toggle is stored under `chrome.storage.local` key `options` (`{ capture_titles: boolean }`).

## Privacy posture

- Only domains on the server-side allowlist are reported. Anything else is ignored.
- Incognito tabs are never tracked (`"incognito": "split"` in `manifest.json`, plus a runtime check on every event).
- URL paths, query strings, and page content are never sent — domain + page title only.
- `chrome.storage.sync` is never used; tokens stay on this device.
- Disconnect from the popup at any time; the device token is also revocable from Jarvis Settings.

## Repo layout

```
extension/
  manifest.json        # MV3 manifest
  vite.config.ts       # @crxjs/vite-plugin build config
  popup.html / .ts     # popup UI (vanilla TS + minimal CSS)
  options.html / .ts   # options page (capture-titles toggle)
  background.ts        # service worker (listeners, queue, flush)
  src/
    api.ts             # fetch wrappers for /exchange, /events, /config
    storage.ts         # typed chrome.storage.local accessors
    queue.ts           # IndexedDB-backed event queue
    classifier.ts      # extractDomain + isAllowed
    content.ts         # scroll-burst content script
  dist/                # build output (gitignored)
```

## Development

```bash
npm run dev        # vite dev server + crxjs HMR
npm run typecheck  # tsc --noEmit
npm run build      # production build
```

For active development, prefer `npm run build` followed by clicking **Reload** on `chrome://extensions` — HMR is flaky for service workers.

## Limitations / known TODOs

- Scroll-burst content script is injected on `<all_urls>` and does the allowlist filter implicitly (the background SW only converts SCROLL_BURST messages into events for allowlist tabs). This means the content script runs (cheaply) on non-allowlist pages too. Future work: switch to dynamic content-script registration when the allowlist arrives.
- Service-worker termination can lose up to ~3 seconds of scroll deltas if Chrome kills the SW between burst windows. Acceptable for V1.
- No retry/backoff jitter on flush failures — we just leave events queued for the next alarm. Add exponential backoff if production traffic justifies it.
