# Jarvis Wellbeing — Chrome Extension

Manifest-V3 Chrome extension that streams attention-site engagement events to your Jarvis instance.

It captures, for an opt-in allowlist of domains only:

- `tab_opened`, `tab_focused`, `tab_blurred`, `tab_closed`
- `idle_30s` (no input for 30 s while on an allowlist tab)
- `scroll_burst` (cumulative scroll distance per ~3 s window)

Events are queued in IndexedDB and flushed in batches every 15 minutes (or on demand).

## The pause during focus (#557)

While a focus block is running (a planned window or a focus session), opening a **tracked site** shows a warm card over the page, drawn in a shadow root so the page can't style it: the block's title, minutes left, this week's change, **"What pulled you here?"** (free text), up to 3 shortcuts, **Back to work** (records it and closes the tab) and **Skip and open**. After an answer the card shows Jarvis's one next step, **Back to it** (closes the tab), **Split '<task>' into steps** when offered (opens `/planner?split_task=<id>` on Jarvis in a new tab) and a quiet "Open <site> for 5 min". Skip and answer let that site open for `open_minutes` (5) without pausing again; the grace is keyed on the tracked domain and kept in `chrome.storage.local`.

- **Never outside focus.** No running window in the cache → no card, no question. Sites whose pause is off, or marked work, never pause (`tracked[].pauses`). Incognito never pauses.
- **No network wait.** `GET /api/mental/pause/context` is cached in `chrome.storage.local` and refreshed on the flush alarm, on service-worker start and on tab activation (at most every 10 s). The card decides from the cached windows against the local clock, so it appears immediately. Only when the cache shows nothing running and is more than 60 s old does the page wait, at most 1.5 s, for one refresh.
- **Never blocks.** If `POST /api/mental/pause` fails the site still opens (grace applies) and the card shows a plain "Noted".
- Content script now runs at `document_start` so the card is up before the page paints.

Decision rules live in `src/pause.ts` (`decidePause`, pure), the card in `src/pause.ts` + `src/pause.css`, messaging in `background.ts` (`PAUSE_CHECK`, `PAUSE_SUBMIT`, `PAUSE_CLOSE_TAB`, `PAUSE_OPEN_PLANNER`).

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
    content.ts         # scroll-burst content script + pause card host
    pause.ts / .css    # pause decision rules (pure) and the shadow-DOM card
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
