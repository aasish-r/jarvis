# T7 findings: Chrome extension helper (issue #623)

**Question (AC5, extension half):** Can a Chrome MV3 extension act as a background helper? While Chrome is open it should notice ready jobs and grant only the category keys they need.

**Answer: yes, with one caveat (the service worker can sleep, see below).** `npm test -w extension-helper` passes 6/6 (3 consecutive runs, ~34 s each), and `npx -w extension-helper tsc --noEmit` is clean. Chromium 1243 under Playwright 1.63.0 (`channel: "chromium"`, new headless) loaded the unpacked extension against the unchanged T2 Worker on `wrangler dev`.

## What is proven (`e2e/helper.spec.ts`, scenario S5)

| Claim | Result |
| --- | --- |
| No helper online: a due `tasks` job and a due `finance` job become `ready` and stay `ready` over 2 alarm periods (extension loaded but unconfigured). | pass |
| Options page stores Worker URL, bearer token, user id and device id in `chrome.storage.local`, registers the device (`platform: chrome-extension`, `role: helper`). | pass |
| Provisioning imports a `tasks` DEK. Only a `w1.kek:ext:1.<iv>.<ct>` string is persisted. The raw DEK is not anywhere in `chrome.storage.local`. Storage holds **only** a `tasks` key, never `finance`. | pass |
| The KEK is an AES-GCM 256 CryptoKey in the extension's IndexedDB with `extractable === false`. | pass |
| After provisioning the `tasks` job ends `done` (`attempts=1`) **3.0–3.1 s later** (test alarm period 6 s; limit asserted at 2 periods + 4 s). The summary decrypts with the tasks DEK. | pass |
| The `finance` job stays `ready`. The one grant request on the wire names only `tasks`, has a UUID `grantId` and the right `deviceId`. | pass |
| Later alarms do not grant again (status: `ready: 1, coverable: 0`). Replaying the captured grant (same `grantId`) returns the earlier result and leaves the raw dump byte-identical. | pass |
| `GET /debug/dump` contains no `never_send` / `pseudonymise` canary, no task title/notes/amount, and no DEK. | pass |
| Least privilege: only the Worker's host was contacted; granted origins are exactly one host pattern; no `<all_urls>`, no content scripts, no static `host_permissions` in the production manifest; permissions are `alarms` and `storage` only. | pass |

## Design notes

- `src/keys.ts` follows `crypto.md` §1 (AAD `jarvis-wrap-v1|userId|dek:tasks:1|kek:ext:1`, 12-byte random IV, `w1.` format). Nothing in the extension logs keys, tokens or bodies; the status record stores job ids and error names only.
- The poll unwraps only the union of categories of jobs it can fully cover, sends one grant, then deletes the key strings. JS cannot zero strings (same limit as T2 finding 8).
- Polls are serialised with `navigator.locks` so overlapping alarms cannot double-grant.
- Modern Web Guidance: the `client-side-encryption` guide is gated behind its volatile-feature opt-in (`set-allow-volatile-features`) because it covers `tmp-webcrypto-modern-algos`. I did not opt in and used only widely shipped WebCrypto (AES-GCM, `getRandomValues`), plus CSP `script-src 'self'`, no inline script, no `innerHTML` (trusted-types friendly).

## Limits and caveats hit

1. **Optional host permission cannot be accepted headlessly.** `chrome.permissions.request` for the Worker origin opens a browser prompt that Playwright cannot click; the call stays pending. So the **test build** (`dist-test/`) pre-grants `http://127.0.0.1/*` via `host_permissions`. The production build (`dist/`) has only `optional_host_permissions` and requests the origin from the options page on the user's click. The prompt flow itself is **not covered by automation**; it needs a manual check in desktop Chrome (T10).
2. **`optional_host_permissions` must list patterns up front**, so the manifest declares `https://*/*` plus loopback as *optional*. Nothing is held until the user approves one origin. A stricter alternative is to ship a per-deployment manifest with the exact Worker origin.
3. **Match patterns ignore the port**, so the grant covers the host, not host:port (Worker URL `https://x.workers.dev` is fine; a shared host with other ports would be included).
4. **Alarm period.** The production build uses `periodInMinutes: 1`. The test build uses 0.1 (6 s), which unpacked extensions allow; packed Chrome clamps to 30 s. I did not measure a real 1-minute period, only that the job completes within 2 periods at 6 s. Expect worst case ~60-120 s from `ready` to `done` on desktop.
5. **MV3 service worker lifetime.** The SW is torn down when idle, but alarms wake it, and the alarm is re-created on install/startup. Not tested: Chrome closed (no helper, by design), laptop sleep, or Chrome's alarm throttling over many hours. T10 should log real `ready`→`done` latency over a day.
6. `wrangler dev` printed a "proxy environment variables" warning in this cloud container; harmless.

## Contract gaps (not silently diverged)

- **api.md says a grant "when nothing is ready changes nothing".** The T2 Worker inserts an empty `grants` row (`results: "[]"`) for it. The tasks, jobs, summaries and devices tables are unchanged, so this is harmless, but strictly the dump changes. Fix: say "changes no job, task or summary".
- **Provisioning is the weak point of this model.** The extension holds a DEK because a user typed it in. In Phase 1 the DEK should arrive from the AMK on an interactive device (e.g. sealed to the extension, or unwrapped by a passkey PRF as in T4) rather than being pasted. A pasted DEK, and the fact that a `tasks` DEK on this machine is usable by anything with the extension's IndexedDB access, is the trade for "helper works while no interactive session is open". An attacker with local code execution as the browser profile could ask the extension to wrap/unwrap; the non-extractable KEK stops exfiltration of the KEK, not use.
- The bearer token is stored in plain `chrome.storage.local`. Fine for a spike; real auth replaces it.

## Files

- `src/background.ts`: alarm + poll + grant. `src/keys.ts`: KEK in IndexedDB, wrap/unwrap. `src/options.*`, `src/provision.*`: the two pages. `src/config.ts`: storage helpers.
- `build.mjs`: `dist/` (production) and `dist-test/` (`--test`: 0.1 min alarm, loopback pre-granted).
- `test-worker/`: wraps the unchanged `spikes/worker` Worker; the only change is that the vault's outgoing `fetch` answers Anthropic locally so the job can finish offline. No file in `spikes/worker` was edited.
- `e2e/helper.spec.ts`, `playwright.config.ts`: S5, with `wrangler dev` started by Playwright (`--persist-to` fresh each run).
