# T13 findings: the assistant's tool loop on the phone ("option A")

**Question.** Can the phone run the assistant's tool loop over an encrypted local cache, so the server never sees plaintext during a conversation? The phone decrypts, runs tools and masks PII, and sends only masked text through a server proxy that holds the Anthropic key.

**Verdict: yes, provisionally.** Option A looks feasible on phones. The device's own cost per turn is small: 9–18 ms for targeted tools at 4–6× CPU throttling, plus 7–11 ms for PII masking, the fail-closed scan and rehydration. One path is expensive: a year-wide aggregate over encrypted columns, such as "food spend this year". Cold, it needs about 13,000 WebCrypto operations and takes 1.4–2.2 s at 4–6×. A device-local encrypted index fixes that path, bringing it to 33–58 ms, and costs one 0.85–1.5 s build after sync. The verdict holds if the Pixel 7 numbers land within about 2× of these, and if iOS passes the secure-context check (see Risks).

## What was built

| Path | What it is |
| --- | --- |
| `app/` | Vite + TypeScript phone web app: one chat screen, a benchmark mode, an engine worker |
| `app/src/cache.ts` | Encrypted cache and the three tools: `spending`, `focus_sessions`, `tasks` |
| `app/src/turn.ts` | Device tool loop: mask → fail-closed scan → proxy → run tool locally → re-mask → rehydrate. Built from `spikes/pii` exports, timed per phase |
| `app/src/fieldcrypto.ts` | `crypto.md` §2 v2 field crypto, `w1.` wrapping through `wrapKey`/`unwrapKey`, and the native hand-off |
| `app/scripts/gen-seed.ts` | Synthetic year as ciphertext, with canaries in names and notes |
| `proxy/` | Worker `jarvis-spike-chat`: masked Messages API forwarder with a content-free log |
| `android/` | Capacitor 9 shell with the `KeyVault` native plugin (Android Keystore / StrongBox) |
| `scripts/measure-on-device.sh` | One-command Pixel run: install, benchmark cold and warm, pull results |

**Data flow.**
1. The seed blob simulates the server sync payload: plaintext ids, dates and statuses, plus `f1.` ciphertexts under per-row record keys. It is downloaded and stored in SQLite on OPFS by a dedicated worker.
2. The AMK reaches the worker as a non-extractable `CryptoKey`, with usages `wrapKey` and `unwrapKey` only.
3. DEKs and record keys are unwrapped with `unwrapKey`, straight into non-extractable keys. No key bytes ever exist in JS, except during the spike's first-run provisioning (see Risks).
4. Tools select rows by plaintext metadata and decrypt only the columns they need. Plaintext lives only in worker and page memory.
5. Tool output is masked by the PII layer (`spikes/pii`) before it leaves. Replies are rehydrated on the device.

**Dataset.** The generator writes 5,000 transactions, 1,000 focus sessions and 2,000 tasks. Merchant, category, amount and note are encrypted; date, status and start/end are plaintext. As ciphertext JSON this is 3.38 MB, 1.61 MB gzipped, and 3.25 MB once stored in SQLite.

**Tests.** All pass and `npm run typecheck -w phone-shell` is clean.

| Suite | Count |
| --- | --- |
| App unit tests (vitest, Node) | 12 |
| Proxy tests (`@cloudflare/vitest-plugin`) | 7 |
| Playwright: privacy test + 1× bench smoke | 2 |
| Android JVM tests | 2 |
| Full bench matrix (only with `BENCH=1`) | 3 more |

What the tests prove:
- The device crypto is byte-identical to `contracts/vectors/field.json` and `wrap.json`.
- The Java hand-off produces exactly the bytes in `app/test/handoff-vector.ts`. That vector was made with `node:crypto` and opens with WebCrypto, so it is a real cross-language check.
- The tools match the generator's ground truth.
- The index path and the per-record path agree.
- No canary appears in any stored cache row.

**Privacy e2e** (`app/e2e/privacy.spec.ts`). It captures every request leaving the app, page and worker, including URL, headers and body. Meanwhile it answers the three questions plus a user message that itself contains a name, a card number and a PAN, all routed through `wrangler dev` of the proxy to a mock Anthropic. The test asserts:
- 7 proxy calls, and 0 canaries in any request.
- Plaintext tool outputs did contain canaries, while the masked ones had 0.
- The PAN is rehydrated back into the UI.
- The proxy's content-free log shows `canaryHits` and `detectorHits` of 0 on every entry.
- The mock upstream saw 0 canaries, and always with the server-held key.

## Results

The desktop columns are the median of 3 runs of `npm run bench -w phone-shell` on an 8-core Linux machine with headless Chromium 153, built with Vite 7.3.8. The raw runs are in `results/provisional-desktop-*.json`.

**How to read these numbers:**
- **Two engines.** DevTools CPU throttling (`Emulation.setCPUThrottlingRate`) only reaches pages. On a worker target it fails with "Operation is only supported for pages, not workers", and it never reaches Chromium's WebCrypto thread pool. So the throttled runs use a main-thread engine: the same code with in-memory SQLite. The real architecture, a worker with OPFS, can only run unthrottled.
- **Decrypt time is still throttled.** In the throttled runs it scales by about 5× at 4× and 7× at 6×. That means it is dominated by main-thread JS (promises, base64, key-object creation), not by AES.
- **No LLM time.** "Device ms" is turn time minus LLM time, with an in-app mock Claude.
- **Cold vs warm.** "Cold" drops the in-memory record keys and plaintext before each of 3 runs and takes the median. "First" is the first query after app start, with a cold JIT too. "Warm" means decrypted values are already cached in worker memory for the session.

| Measure | Worker + OPFS, 1× | Main thread, 1× | **4× (mid-range proxy)** | **6× (low-end proxy)** | Pixel 7 (run `measure-on-device.sh`) |
| --- | --- | --- | --- | --- | --- |
| Initial sync: fetch + parse + insert, 8,000 rows, 3.38 MB (local fetch) | 695 ms | 399 ms | 1,437 ms | 1,884 ms | _tbd_ |
| …of which SQLite insert | 544 ms | 255 ms | 1,191 ms | 1,618 ms | _tbd_ |
| "Food this year", first query after start | 532 ms | 390 ms | 1,542 ms | 2,526 ms | _tbd_ |
| "Food this year", per-record, cold (4,797 rows: 4,797 unwraps + 8,149 decrypts) | 327 ms | 305 ms | 1,399 ms | 2,228 ms | _tbd_ |
| …of which WebCrypto (unwrap + decrypt) | 274 ms | 251 ms | 1,251 ms | 1,848 ms | _tbd_ |
| "Food this year", warm (plaintext cached for the session) | 51 ms | 54 ms | 193 ms | 322 ms | _tbd_ |
| Build the device-local index (one-off after sync; blob 371 KB) | 264 ms | 250 ms | 847 ms | 1,492 ms | _tbd_ |
| **"Food this year" from the index, cold** (1 blob decrypt) | 13 ms | 11 ms | **33 ms** | **58 ms** | _tbd_ |
| "Hours focused today", cold / warm (3 rows) | 4 / 3 ms | 4 / 2 ms | 9 / 6 ms | 13 / 9 ms | _tbd_ |
| "Open tasks", cold (count + 10 rows decrypted) | 5 ms | 4 ms | 13 ms | 18 ms | _tbd_ |
| PII mask + fail-closed scan + rehydrate, per turn | 2.3 ms | 2.1 ms | 7.5 ms | 10.7 ms | _tbd_ |
| Full turn through the proxy (wrangler dev, mock Anthropic), total / device part | 33 / 2 ms | 33 / 2 ms | 51 / 7 ms | 57 / 12 ms | _tbd_ (add `T13_PROXY`) |
| AMK ready: web IndexedDB first run / Android Keystore hand-off | 7 ms / n.a. | 7 ms / n.a. | 15 ms / n.a. | 19 ms / n.a. | _tbd_ (keystore ms reported) |

**Other numbers:**
- Request size per round is about 3.9 KB for the food question, with tool definitions included.
- Download of the 1.61 MB gzipped seed is not in the sync row above (the fetch was local). It adds about 1.3 s at 10 Mbps, or about 6.5 s at 2 Mbps. Per-record keys make up about a quarter of the seed: each row carries a 94-byte `w1.` record key, and each field repeats its `rk:` keyId of about 30 bytes.
- On the device, the bench also records the Keystore unwrap time (StrongBox or TEE), WebView launch time (`am start -W`), the VFS actually used, and the storage quota and persistence state.

## Cache library: `@sqlite.org/sqlite-wasm` (3.55.0) with the `opfs-sahpool` VFS in a dedicated worker

**Why this one:**
- It is the official SQLite WASM build, with a synchronous VFS on OPFS sync access handles.
- **It needs no COOP/COEP.** The `opfs` VFS needs SharedArrayBuffer, which needs headers that Capacitor's asset loader doesn't send by default.
- It works in desktop Chrome and should work in Android WebView, which tracks Chrome (sync access handles in dedicated workers since Chromium 102). Headless Chromium ran on `opfs-sahpool` with no fallback.
- If OPFS is unavailable, the engine falls back to in-memory SQLite and the bench reports `memory-fallback`. The Pixel run shows which one the WebView used.

**Rejected:**
- **sql.js:** the whole database lives in memory, and every persist rewrites the whole file.
- **npm `wa-sqlite`:** stale at 1.0.0. Its IndexedDB VFS is asynchronous and slower.
- **sqlite-wasm's Worker1/Promiser API:** deprecated upstream on 2026-04-15.
- **`@capacitor-community/sqlite` (native SQLite or SQLCipher):** it splits the code between web and native and returns rows over the bridge as JSON. It is the fallback if iOS WebView storage proves unreliable.

## Native plugins

### Android (built: `android/app/src/main/java/com/jarvis/spike/phoneshell/`)

`KeyVaultPlugin` is a local Capacitor plugin, registered in `MainActivity`:
- `provision`: generates an AES-256-GCM Keystore key with `setIsStrongBoxBacked(true)`, falling back to TEE on `StrongBoxUnavailableException`, and with no user-auth gate. It encrypts the AMK with AAD `jarvis-device-wrap-v1|<userId>|amk:amk:1` and stores `iv.ct` in SharedPreferences. It reports the security level from `KeyInfo`.
- `handoff` (every app start):
  1. Keystore-decrypt the AMK.
  2. Generate an ephemeral P-256 key and do ECDH with the page's ephemeral key.
  3. Derive the KEK: HKDF-SHA256 with salt `jarvis-handoff-v1` and info `amk-handoff|b64u(pagePub)|b64u(nativePub)`.
  4. AES-GCM-encrypt the AMK under the KEK, with AAD `jarvis-handoff-v1|<userId>|amk:amk:1`.
  5. Zero all buffers.

  The page then calls `unwrapKey`, which yields a **non-extractable** AMK. The AMK's bytes never become a JS string. Only a ciphertext crosses the bridge.
- `launchArgs`, `saveResult` and `reset` exist for the benchmark script.

Build notes:
- Capacitor 9.2 needs **JDK 21** (installed at `~/.local/jdk-21`), AGP 9.4.1, Gradle 9.8.2 and `platforms;android-37.0` (installed with sdkmanager).
- `scripts/build-apk.sh` builds the debug APK at `android/app/build/outputs/apk/debug/app-debug.apk`, about 7.2 MB, and runs the JVM tests.
- `allowBackup="false"`: the Keystore-wrapped AMK would be useless after a restore anyway.

### iOS (not buildable on Linux; equivalents from sources)

- **Shell.** Capacitor iOS runs the same bundle in WKWebView from `capacitor://localhost`. A local plugin is a Swift `CAPPlugin` that conforms to `CAPBridgedPlugin` ([custom native code](https://capacitorjs.com/docs/ios/custom-code)).
- **Key storage.** The Secure Enclave holds only P-256 keys, not AES keys ([Protecting keys with the Secure Enclave](https://developer.apple.com/documentation/security/protecting-keys-with-the-secure-enclave)). So wrap the AMK with an SE key through `SecKeyCreateEncryptedData` using `.eciesEncryptionCofactorVariableIVX963SHA256AESGCM`, and store the blob in the Keychain with `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`.
- **Hand-off.** The hand-off is plain CryptoKit: `P256.KeyAgreement`, `HKDF<SHA256>` and `AES.GCM` ([CryptoKit](https://developer.apple.com/documentation/cryptokit)). The same `handoff-vector.ts` can back an XCTest.
- **Passkeys.** WKWebView supports WebAuthn when the app's Associated Domains include `webcredentials:` for the RP ID ([Supporting passkeys](https://developer.apple.com/documentation/authenticationservices/supporting-passkeys)). The page origin is `capacitor://localhost`, which can't use the Jarvis RP ID, so use a native plugin on `ASAuthorizationPlatformPublicKeyCredentialProvider` instead. PRF came in iOS 18 ([developer forum thread on PRF](https://developer.apple.com/forums/thread/733413)). Early iOS 18 builds had hybrid and cross-device PRF bugs ([thread 764730](https://developer.apple.com/forums/thread/764730), [thread 774112](https://developer.apple.com/forums/thread/774112)).
- **Storage.** WebKit's storage policy gives non-browser apps up to 15% of disk per origin. It evicts under storage pressure or after a period without interaction, and grants `persist()` by heuristics ([Updates to storage policy](https://webkit.org/blog/14403/updates-to-storage-policy/)).

### Passkey/PRF unlock in the shell (researched, not built)

| Option | What it needs | Verdict |
| --- | --- | --- |
| WebView WebAuthn on Android (`WebSettingsCompat.setWebAuthenticationSupport(settings, WEB_AUTHENTICATION_SUPPORT_FOR_APP)`, androidx.webkit ≥ 1.12; Capacitor 9 ships 1.17.1) | Digital Asset Links between the app and the RP domain, and a page origin that is valid for the RP ID ([Credential Manager in WebView](https://developer.android.com/identity/sign-in/credential-manager-webview)). Capacitor serves from `https://localhost`, so the RP ID wouldn't match. Capacitor's `server.hostname` can make the local origin `https://app.<jarvis-domain>`, but that shadows the real host inside the WebView. PRF passthrough in WebView is undocumented. | Possible but fragile. Needs a device test. |
| **Native Credential Manager plugin** (`androidx.credentials`, `GetPublicKeyCredentialOption(requestJson)` with `extensions.prf.eval.first = SHA-256("jarvis-prf-v1")`) | Asset links for the RP and one plugin method. **Derive the KEK and unwrap the AMK natively**, then hand it into the WebView through the KeyVault ECDH hand-off. Then the PRF output never reaches JS, which also defuses T4's `toJSON()` leak. | **Recommended** for both Android and iOS (AuthenticationServices). |

Why not built: it can't be verified without the Pixel, which is unplugged, and an RP domain with `assetlinks.json`. The owner-device PRF check is already T10's job.

## Proxy `jarvis-spike-chat`

**Deployed:** https://jarvis-spike-chat.swara-sadhana.workers.dev (version `fd154e54`). Free plan, `observability` off, `workers_dev` only. **No secrets set.** It answers `503 not-configured` until both `ANTHROPIC_API_KEY` and `SPIKE_TOKEN` are set. `/health` reports `configured`.

**Before forwarding, it requires:**
- the bearer `SPIKE_TOKEN`, compared in constant time;
- a body of 256 KB or less;
- a model on the allowlist (`claude-haiku-5-5`) and `max_tokens` of 2048 or less;
- **zero canaries** from `contracts/canaries.json` (case-insensitive, raw body plus decoded strings, so `\u` escapes are caught) and **zero `pii` detector hits**.

Any hit is refused with `422 pii-blocked` and never forwarded.

**Each request leaves one log entry:** `{status, outcome, requestBytes, responseBytes, canaryHits, detectorHits, upstreamMs, model}`. It goes to `console.log` (visible in `wrangler tail`) and to an in-memory ring at token-guarded `GET /log`. Tests assert the entry carries no request text.

**CORS** allows only the shell and local origins.

**Spike shortcuts:** the response is buffered, not streamed (the `pii` `readStream` already handles SSE), and auth is a shared token.

## Risks

1. **Aggregates over per-record-key ciphertext.** Category and amount are ciphertext under one key per row (crypto.md §2 v2), so "spend on X this year" costs one unwrap plus one to three decrypts per row in range: about 13k operations per year of transactions.
   - The cost scales linearly with history. Five years is about 65k operations, roughly 7–11 s cold at 4–6×.
   - **The device-local index fixes it**: one `f1.` blob per table under a device-only key `idx:local:1`, wrapped `w1.` by the AMK. It is rebuilt after each sync and never leaves the device. A device compromise exposes nothing new, because the device holds the AMK anyway.
   - **Contract gaps:** `idx:local:1` falls outside the keyId grammar v2. The AMK needs the `wrapKey` usage to create the index key.
   - The alternative is page-level encryption (SQLCipher or SQLite3MC), which is fast but puts raw key bytes in WASM or native memory instead of non-extractable WebCrypto keys.
2. **Plaintext metadata answers some questions for the server too.** "Hours focused today" needs no decryption at all, because start and end are plaintext (§2 allows timestamps). The server can compute the same answer. That is a policy choice worth stating in the ADR.
3. **Measurement fidelity.** Desktop throttling is a CPU-only proxy. It reaches neither workers nor WebCrypto, and it ignores memory bandwidth, big.LITTLE scheduling and thermal throttling. First-query numbers also include JIT warm-up. Use the Pixel column for decisions.
4. **WebView quirks.**
   - Trusted Types is enforced by CSP (`require-trusted-types-for 'script'`). The worker URL goes through a one-URL policy, and Vite's `?worker` wrapper would otherwise be blocked. Capacitor's `native-bridge.js` and the bundle have no TT sinks (checked).
   - The WebView version varies by device and updates through Play. Old WebViews without OPFS sync access handles fall back to memory (no persistence), so set a minimum WebView version.
   - **iOS:** whether `capacitor://localhost` is a secure context has varied by iOS version, and `crypto.subtle` is only exposed in secure contexts ([Ionic forum](https://forum.ionicframework.com/t/crypto-subtle/206836), [WebKit bug 220184](https://bugs.webkit.org/show_bug.cgi?id=220184)). Check `isSecureContext` and `crypto.subtle` on the target iOS before committing.
5. **Storage limits and eviction.**
   - Headless Chrome reported `persisted: false` with a quota of about 2.1 GB.
   - On Android, WebView data is app data: it is cleared with the app's storage, not by the browser's LRU. The Pixel run records `persist()`.
   - On iOS, WKWebView storage can be evicted under pressure or inactivity (15% of disk per origin). Treat the cache as rebuildable from the server, never as the only copy. Use native SQLite on iOS if eviction shows up.
6. **Initial sync on a new device.** About 1.6 MB gzipped per year of this dataset, plus 1.4–1.9 s parse and insert at 4–6×, plus about 0.85–1.5 s to build the index. That is fine for one year, but Phase 1 should sync in pages (newest month first, NDJSON) so chat works within seconds. JSON-parsing the whole blob in one go also spikes memory.
7. **Key arrival.** The spike's first run passes the fake AMK as base64 over the bridge to `provision`. In Phase 1 it should come from a native PRF unwrap (above), so the AMK never crosses into JS. Every later start uses the ECDH hand-off, which carries ciphertext only.
8. **Passkeys in the shell.** WebView WebAuthn and the RP ID don't line up with a local origin. Native plugins are needed on both platforms (above). T4's open item, a synced passkey without its PRF secret, applies here too.
9. **What the server still sees.** Masked text, merchant brands kept in clear (Swiggy, BESCOM), totals and dates go through the proxy to Anthropic, as AC6 allows. The proxy's own guard is defence in depth, not the primary control.

## On-device measurement (for the orchestrator, after 2026-12-18 15:17Z)

```sh
spikes/phone-shell/scripts/measure-on-device.sh            # uses the built APK; add --build to rebuild, -s SERIAL for a specific device
# optional, one real Claude turn through the deployed proxy once its secrets are set:
T13_PROXY=https://jarvis-spike-chat.swara-sadhana.workers.dev T13_TOKEN=<SPIKE_TOKEN> spikes/phone-shell/scripts/measure-on-device.sh
```

The script:
1. Installs the APK.
2. **Cold run:** `pm clear`, then launches with `--ez bench true`. This covers Keystore provisioning, initial sync, the cold queries and the index.
3. **Warm run:** launches again on the existing cache. This covers the Keystore hand-off and queries from OPFS.
4. Reassembles `T13RESULT` chunks from logcat, falling back to `run-as … files/t13-result.json`.
5. Writes `results/device-<stamp>-{device,cold,warm}.json` and prints a summary through `scripts/summarize.mjs`.

Copy the cold and warm numbers into the Pixel 7 column above.
