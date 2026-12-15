# T4 findings: passkey PRF unlock (AC2)

**Question.** Can a passkey's WebAuthn PRF output unwrap the account master key (AMK) on every device where the passkey syncs, with the server never seeing the PRF output, the KEK or the AMK?

**Answer so far: yes in Chromium with a virtual authenticator. The owner-device check (Chrome + Pixel 7 on Google Password Manager) is still open and runs in T10.**

## What is built

- `src/worker.ts`: a Cloudflare Worker (wrangler 4.173.1) that serves the static page and a JSON API. One SQLite-backed Durable Object, `PrfStore`, holds challenges, credentials, short-lived sessions and one `w1.` string per credential.
  - `POST /api/register/options|verify`, `POST /api/login/options|verify`, `PUT /api/wrapped`.
  - RP ID is the request hostname, so the same code runs on `localhost` and on `*.workers.dev`.
  - Writes are first-write-wins: a second upload returns `409 already_wrapped`, so the AMK that other devices already hold can't be orphaned.
  - `observability` is off, and the Worker never logs bodies.
- `src/client.ts`: the page logic.
  - Register: create a discoverable passkey (`residentKey: required`, `userVerification: required`) with PRF evaluated at creation using the fixed salt. If the authenticator reports `prf.enabled` without results, it makes one assertion to get them.
  - First device: generate the AMK, wrap it as `w1.prf:amk:1.…`, and upload only that string.
  - Any device: discoverable sign-in with PRF, download `w1.`, and `unwrapKey` straight into **non-extractable** AES-GCM and HMAC CryptoKeys in IndexedDB. The AMK bytes never reach JS on the unwrap path.
  - Shows the AMK fingerprint, the PRF fingerprint, where the PRF came from (`create` or `get`), the support line (`getClientCapabilities`) and timings. Also shows a "PRF not supported by this authenticator" state.
- `src/crypto.ts`: salt, HKDF KEK, wrap/unwrap and fingerprints, per `contracts/crypto.md` §1. It runs unchanged in the browser and in Node.

## What is proved (automated)

`cd spikes && npm install && npm test -w prf && npx -w prf tsc --noEmit` all pass (Chromium 158, Playwright 1.63.0).

**Unit tests** (`test/crypto.test.ts`, 10 pass) use `node:crypto` as an independent oracle:
- The salt is `SHA-256("jarvis-prf-v1")`.
- The KEK equals `hkdfSync(sha256, prf, "jarvis-prf-kek", "amk-wrap|"+b64u(credId), 32)` and is bound to the credential id.
- Wrapping with a fixed IV matches an independent AES-256-GCM implementation byte for byte, with the contract AAD.
- Every wrap uses a fresh IV.
- Unwrapping fails closed on a wrong user id, key id, KEK id, credential, PRF output, or a tampered ciphertext.
- Unwrapped keys are non-extractable.
- Both fingerprints match the oracle.
- The `contracts/vectors/wrap.json` vectors run automatically once T3 lands them. They are skipped on this branch.

**E2E tests** (`e2e/prf.spec.ts`, 5 pass) use the CDP WebAuthn virtual authenticator (`hasPrf`, `hasResidentKey`, UV):
1. Register → wrap → upload. The key survives a reload, because it lives in IndexedDB. Then every byte of site state is wiped (`Storage.clearDataForOrigin` "all") and the page reloads, giving a fresh profile with the same synced passkey. Discoverable sign-in → unwrap → **the same AMK fingerprint and the same PRF fingerprint**.
   - The test then evaluates PRF on its own, derives the KEK in Node and unwraps the server's `w1.` string. That gives the same AMK fingerprint the page showed.
   - A request interceptor checks every request URL and body across both "devices" for the PRF output, the KEK and the AMK in base64url, base64 and hex. None appear.
   - Exactly one upload happened, and it was the `w1.` string.
   - There were no console errors or CSP violations, and an `innerHTML` write is blocked by Trusted Types.
2. A passkey copied into a **new browser context** without its PRF secret: the signature still verifies server-side, but the page shows "PRF not supported", and nothing is unwrapped or uploaded.
3. An authenticator without PRF shows the unsupported state and uploads nothing.
4. The server returns `400 prf_output_must_not_be_sent` for any WebAuthn response that carries `clientExtensionResults.prf.results`.
5. The page is served with a strict CSP: `script-src 'self'`, `require-trusted-types-for 'script'` and `trusted-types 'none'` (no policies needed, because every DOM write is `textContent`).

The interceptor was checked against a deliberate leak: with the client's strip and the server guard disabled, test 1 fails with "secret in body of /api/register/verify".

## Findings that matter for the ADR

1. **`PublicKeyCredential.toJSON()` leaks the PRF output.** Chrome serialises `clientExtensionResults.prf.results.first` as base64url. Sending `credential.toJSON()` to the server, which is what Modern Web Guidance and every passkey tutorial do, hands the server the PRF output and so the KEK. Two defences are needed, and the spike has both:
   - the client keeps only `prf.enabled` in `clientExtensionResults`;
   - the server rejects any body with `prf.results`.

   Proposed `crypto.md` addition: *"Clients MUST strip `clientExtensionResults.prf.results` before sending a WebAuthn response; servers MUST reject one that carries it."*
2. **`@simplewebauthn/server` 14.2.0 runs in workerd** with no `nodejs_compat` flag. It handles registration and authentication verification (ES256, `attestation: none`). No hand-rolled Web Crypto verification was needed.
3. **The CDP virtual authenticator can't export a credential's PRF (hmac-secret) seed.** `WebAuthn.Credential` has no field for it. A credential copied with `getCredentials` → `addCredential` into another browser context returns **no** PRF results.
   - So the brief's "new browser context with the same virtual credential" can't produce the same PRF in automation. The test uses the faithful stand-in described in E2E test 1: same authenticator, all site state wiped.
   - The real cross-device proof has to happen on owner hardware (T10).
   - It also shows a real risk: a provider that syncs the key pair but not the hmac-secret gives a passkey that signs in but can't unlock. The page reports this as "PRF not supported", and Phase 1 needs a recovery path for it.
4. With `hasPrf`, the virtual authenticator returns `prf.results` **at creation**, so registration needs no second ceremony. The `enabled`-without-results path, which makes one extra assertion, is implemented but not exercised by automation. T10 records which path Google Password Manager takes (the page shows "PRF from").
5. **Unwrapping straight into non-extractable keys works:** `unwrapKey` into AES-GCM (for wrapping DEKs) and into HMAC (for the fingerprint), from the same `w1.` string. One AMK needs two CryptoKey objects, because a CryptoKey has one algorithm. On the first device the AMK exists once as an extractable key, only long enough to be wrapped.

## Contract gaps (no silent divergence; proposed fixes)

- **The `kekId` for the PRF KEK and the `wrappedKeyId` for the AMK are not defined.** The spike uses `prf:amk:1` and `amk:amk:1`, following the `<kind>:<category|"amk">:<version>` pattern. Proposal: write both into `crypto.md` §1.
- **`userId` in the wrap AAD** is, in this spike, the WebAuthn user handle (16 random bytes, b64u), because there's no account system. Proposal: define `userId` as the canonical account id and use it as the user handle too.
- **One `w1.` string per credential.** The KEK is bound to the credential id, so each passkey needs its own wrap of the AMK. Adding a second passkey means re-wrapping from a device that is already unlocked. Proposal: `crypto.md` should say the wrapped AMK is stored per `(userId, credentialId)`.
- **RP ID.** The brief says to use the request hostname, which this spike does. Modern Web Guidance says to pin a constant RP ID. Phase 1 should pin it, because passkeys are bound to it forever.

## Limits hit

- **Cloudflare:** none locally. The dry-run bundle is 724 KiB (133 KiB gzip), well under the Free plan's 3 MB. The Free plan's 10 ms CPU cap wasn't measured, because there's no deployed run yet. Verification uses native Web Crypto (P-256 ECDSA), so it should fit, but T8/T10 should confirm. A failure caused only by the CPU cap counts as "re-run on Paid".
- **Browser:** the CDP limitation in finding 3. Modern Web Guidance gated its `client-side-encryption` guide behind a volatile-feature opt-in (`npx modern-web-guidance@latest set-allow-volatile-features`). That guide covers the modern-algos WebCrypto feature, which this spike doesn't use (AES-GCM and HKDF are Baseline), so the gate wasn't unlocked.

## Numbers (local workerd + headless Chromium 158, virtual authenticator)

| Step | Time |
| --- | --- |
| `credentials.create` with PRF | ~2 ms |
| HKDF + wrap | <1 ms |
| `credentials.get` with PRF | ~1 ms |
| Server assertion verify round trip (Worker → DO → simplewebauthn) | 10–13 ms |
| HKDF + `unwrapKey` ×2 | <1 ms |

The `w1.` string is 94 characters. The virtual-authenticator times say nothing about real biometric prompts: T10 records the real numbers, which the page shows under "Timings".

## Owner steps for T10 (Chrome desktop + Pixel 7)

1. Deploy: `cd spikes/prf && npm install && npm run deploy`. Note the `https://jarvis-prf-spike.<subdomain>.workers.dev` URL.
2. On desktop Chrome, signed in to the Google account with passkey sync on, open the URL. Write down the support line. Type a made-up user name, tap **Create passkey**, and save it to **Google Password Manager**. Write down the AMK fingerprint, the PRF fingerprint and "PRF from".
3. On the Pixel 7, wait for the passkey to sync, open the same URL in Chrome and tap **Sign in with passkey and unlock**. Pick the synced passkey and confirm with the fingerprint sensor or screen lock. Check that both fingerprints match desktop.
4. On desktop, create a **new Chrome profile** signed in to the same Google account (passkey sync on), open the URL and tap **Sign in with passkey and unlock**. Check that both fingerprints match.
5. Back in the first profile, tap **Forget key on this device**, then reload. "This device holds no AMK" should show. Unlock again and check that the AMK fingerprint is unchanged.
6. If any device shows "PRF not supported by this authenticator", or the fingerprints differ, screenshot the page, including the support line.
7. Record for each device in `spikes/results/`: browser and OS version, the support line, "PRF from", both fingerprints and the timings line.
