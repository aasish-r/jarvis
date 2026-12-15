# T3 findings: crypto support and cross-language vectors (AC3)

**Answer: yes, with one runtime flag in workerd and BouncyCastle on Android.** `MLKEM768-X25519` sealing works natively in Chromium 160 and in workerd, where it needs the `webcrypto_modern_algorithms` compatibility flag. Android 17 has no public raw KEM API, so it uses BouncyCastle's X-Wing. Every runtime passes every shared vector: 6 field, 5 wrap, and 18 seal vectors (6 each sealed by workerd, Chromium and the Pixel 7). TypeScript and Kotlin agree byte for byte. No code path accepts or produces a classical-only suite, and a demanded native primitive that is missing fails closed.

Date: 2026-12-15. Raw evidence: `results/*.json` and `../android-crypto/results/*.json`. These files hold only names, booleans, sizes and timings, never keys.

## 1. Support table

"Native" means the runtime's own WebCrypto or JCA passed a real round trip (`SubtleCrypto.supports` plus generate, encapsulate and decapsulate, or encrypt and decrypt) and matched the fallback byte for byte.

| Runtime | MLKEM768-X25519 KEM | ChaCha20-Poly1305 | HKDF-SHA-384 (contract-size info, ~1.3 KB) | Path used by the spike |
| --- | --- | --- | --- | --- |
| **workerd 2026-12-08** (wrangler 4.173.1, compat date 2026-12-08) **with** `compatibility_flags = ["webcrypto_modern_algorithms"]` | native ✅ | native ✅ | native ✅ | all native |
| workerd 2026-12-08, default flags | ❌ (`NotSupportedError`; no `encapsulateBits`, no `SubtleCrypto.supports`) | ❌ | native ✅ | noble X-Wing + noble ChaCha, native HKDF |
| workerd 2026-08-15 (bundled by the deprecated `@cloudflare/vitest-pool-workers` 0.23.0) | ❌ (flag does not exist yet) | ❌ | native (probed only with a short info) | noble (probed by hand, not in CI) |
| **Chromium 160.0.8195.19** (Playwright bundled Chromium and headless shell, no flags) | native ✅ | native ✅ | native ✅ | all native |
| System Chrome | not installed on this machine, so not tested (the test skips it and records `installed:false`) | | | |
| Node 24.22.3 (OpenSSL 3.5.9) | native ✅ (experimental warning) | native ✅ | ⚠️ native only up to 1024 B of `info`; the contract's info is larger, so this uses noble | native KEM and AEAD, noble HKDF |
| **Android 17 / API 37, Pixel 7** (patch 2026-12-05) | ❌ no public raw KEM: Conscrypt has `KeyPairGenerator`/`KeyFactory` `XWING` and `ML-KEM-768`, but `javax.crypto.KEM` is hidden from apps, and X-Wing is only reachable through Conscrypt HPKE (`XWING/HKDF_SHA256/*`, RFC 9180), which is a different envelope | native ✅ (Conscrypt `ChaCha20/Poly1305/NoPadding`) | ❌ no public API (`javax.crypto.KDF` is hidden). The BouncyCastle HKDF output matches an HKDF built on the platform's HmacSHA384 | BouncyCastle 1.87 X-Wing + native ChaCha + BouncyCastle HKDF |

Notes:
- **workerd:** the flag is a normal opt-in flag, not an experimental one. A bare `workerd serve` without `--experimental` accepts it. At compat date 2026-12-08 it is not on by default. Nothing was deployed, so production acceptance of the flag is unconfirmed (one `wrangler deploy` will tell). **T2's `wrangler.toml` must set it**, or the Worker silently gets the noble path. That is still X-Wing and still correct, but costs about 4 ms of CPU per seal or open (§5).
- **Android X-Wing keys:** Conscrypt `KeyFactory("XWING")` imports the contract's 32-byte `raw-seed` and 1216-byte `raw-public` (as `EncodedKeySpec` with format `raw`). Its PKCS#8 encoding ends with the seed, and its X.509 encoding ends with the same public key BouncyCastle derives. Android stores the same keys natively. It just cannot encapsulate or decapsulate them outside HPKE.
- `@noble/post-quantum/webcrypto.js` says some runtimes can't export `MLKEM768-X25519` as `raw-seed` or `raw-public`. All three native runtimes here export both.

## 2. Combiner: WebCrypto `MLKEM768-X25519` is X-Wing

This is recorded in `contracts/crypto.md` §3. The check runs in every native runtime (`src/probe.ts` `combinerCheck`, asserted in the Node, workerd and Chromium tests). For a random 32-byte seed:
- `importKey('raw-seed')` → `getPublicKey` → `exportKey('raw-public')` gives the same bytes as noble `ml_kem768_x25519.keygen(seed).publicKey` (X-Wing, label `\.//^\`);
- a native capsule decapsulates with noble from the same seed, and a noble capsule decapsulates natively, giving the same 32-byte secret.

BouncyCastle 1.87 `XWingPrivateKeyParameters(seed)` derives the same public key (checked on the JVM and in `VectorTest` on the device), and Android opens all native-sealed vectors. Sizes: seed 32, public key 1216, capsule 1120, shared secret 32.

## 3. Vectors (`contracts/vectors/`)

| File | Count | Producer | Checked by |
| --- | --- | --- | --- |
| `field.json` | 6 | TS (deterministic test material from `SHA-256("jarvis-t3-vector|"+label)`) | Node, workerd (native and default), Chromium, Android. Each checker decrypts and also re-encrypts with the fixed IV to get the identical `stored` |
| `wrap.json` | 5 | TS. kekIds `amk:amk:1`, `prf:amk:1`, `recovery:amk:1` | same as above |
| `seal.json` | 18 | 2 suites × 3 messages, from each of workerd (native), Chromium (native) and Android (BouncyCastle + Conscrypt) | Node (auto and all-noble), workerd (all-native, all-noble, default-flags noble), Chromium (all-native and all-noble), Android (auto and all-BouncyCastle) |

Regenerating them: `npm run vectors -w crypto` rebuilds field, wrap and the workerd and Chromium seal vectors, keeping the Android ones. After the device run, `node crypto/scripts/gen-vectors.ts --android "<…>/connected_android_test_additional_output/…/android-seal.json"` swaps in new Android-sealed vectors, but only once they open in Node.

Negative tests, the same in TS and Kotlin:
- tampered `ct`, `c` or `iv`, a wrong seed, a wrong `keyId`, a wrong `extraAad`, a moved row or column, a wrong userId or wrappedKeyId all throw;
- a header with a classical suite (`x25519-…`), a PQ-only suite, `version: 2`, an extra field, or the same fields re-spaced (different bytes) is rejected;
- sealing to a 32-byte (classical) public key is refused;
- demanding `native` where it is missing throws "fail closed" (workerd default flags, Android KEM and HKDF, Node HKDF).

## 4. Android Keystore and StrongBox (owner-approved design)

An AndroidKeyStore AES-256-GCM key with `setIsStrongBoxBacked(true)` and **no** user-auth requirement. Each operation is one `Cipher.doFinal`, after 3 warm-up operations.

| | StrongBox | TEE (same spec without StrongBox, for comparison) |
| --- | --- | --- |
| Accepted | **yes**, `securityLevel = STRONGBOX`, `userAuthRequired = false` | yes, `TEE` |
| Key generation | 85 ms | 15 ms |
| Wrap or unwrap a 32-byte key, n=30 | encrypt p50 **35.5 ms** / p90 39.3 / max 41.9; decrypt p50 **34.7 ms** / p90 38.0 / max 40.1 | encrypt p50 3.7 / p90 5.6; decrypt p50 3.8 / p90 5.5 |
| 4 KiB, n=15 | encrypt p50 85.7 / p90 97.2; decrypt p50 83.8 / p90 87.5 | about 2.8 ms both ways |

Takeaway: StrongBox works without user auth. At about 35 ms per call it suits unwrapping the AMK or a few DEKs once per grant or app start. It is far too slow for per-field encryption, which should use the unwrapped DEKs in memory, as the design already does. The keys were deleted after the test, and AGP uninstalled `com.jarvis.spike.crypto` and its test APK after each run (checked with `pm list packages --user 0`).

## 5. Fallback cost

**Bundle size** (`npm run bundle-size -w crypto`, esbuild, ESM, minified, gzip -9). The entry is seal/open, field encryption and wrap/PRF. The Worker and the web page come out the same because the code has no platform branches.

| Variant | Minified | Gzipped | Extra over native-only |
| --- | --- | --- | --- |
| native-only | 7.4 KiB | 2.6 KiB | 0 |
| + all fallbacks (X-Wing + ChaCha + HKDF) | 81.3 KiB | 29.5 KiB | **+26.9 KiB gz** |
| + X-Wing only | 63.7 KiB | 22.6 KiB | +20.0 KiB gz |
| + ChaCha20-Poly1305 only | 17.8 KiB | 7.1 KiB | +4.5 KiB gz |
| + HKDF-SHA-384 only | 17.0 KiB | 6.4 KiB | +3.8 KiB gz |

Android: `bcprov-jdk18on-1.87.jar` is 7.3 MB and the unshrunk debug APK is 8.5 MB. R8 would strip most of it, but release-size cost was not measured.

**CPU** (`npm run bench -w crypto`, Node 24, 1 KiB message, mean of 50): native KEM and AEAD take 0.95 ms to seal and 1.15 ms to open; all-noble takes 4.0 ms to seal and 3.7 ms to open. workerd cannot time itself because its timers freeze while code runs. On the Free plan's 10 ms CPU cap, a noble open is a noticeable share of the budget per request. Keep the native flag on.

## 6. Blockers and contract issues

No blockers for AC3. Things T2, T6 and the ADR should know:
1. **workerd needs `compatibility_flags = ["webcrypto_modern_algorithms"]`** (§1). Without it, the Worker falls back to noble, which is correct but slower. Deploy-time acceptance of the flag is unverified.
2. **Contract: HKDF `info` = the whole AAD (~1.25 KB+) exceeds Node/OpenSSL's 1024-byte HKDF info cap.** workerd, Chromium, BouncyCastle and noble accept it, so no target runtime is affected and Node simply uses noble. If the ADR wants native HKDF everywhere, set `info = SHA-384(aad)` and keep the full `aad` as the AEAD AAD. The spike did **not** diverge from the contract.
3. **Contract: kekIds are not pinned for the AMK and its KEKs.** The vectors use `amk:amk:1` (AMK as a KEK), `prf:amk:1` (passkey-PRF KEK) and `recovery:amk:1`. T4 should use the same names or the contract should fix them.
4. **Android has no native KEM or HKDF for apps** (both JDK APIs are present but hidden on API 37). BouncyCastle X-Wing is the shipping path for now. If a later Android exposes `javax.crypto.KEM("XWING")`, its keys are already compatible (§1 notes).
5. Modern Web Guidance gated its `client-side-encryption` guide: it covers the volatile feature `tmp-webcrypto-modern-algos` and asks for an opt-in with `npx modern-web-guidance@latest set-allow-volatile-features`. T3 did not opt in. The WebCrypto code here was written from the WICG Modern Algorithms API shape and verified empirically. The guide's checklist (AEAD, fresh 12-byte IVs, pinned suites, header and capsule in the AAD) is already in the contract and is followed.
6. `@cloudflare/vitest-pool-workers` is deprecated and bundles an older workerd (2026-08-15) with no PQ support. The spike uses `@cloudflare/vitest-plugin` 1.11.3 (workerd 2026-12-08). Other workspaces should do the same.
7. System Chrome is not installed on the owner's machine, so only Playwright's Chromium 160 was tested.

## 7. How to run

```sh
cd spikes && npm install && npx playwright install chromium
npm test -w crypto          # Node + wrangler-dev workerd + Chromium (Playwright), then in-workerd tests (modern and default flags)
npm run vectors -w crypto   # regenerate vectors (keeps the android ones)

cd android-crypto           # standalone Gradle project; Pixel 7 over adb
ANDROID_HOME=~/Android/Sdk JAVA_HOME=~/.local/jdk-17 <gradle 8.11.1> connectedDebugAndroidTest
# results + android-seal.json: app/build/outputs/connected_android_test_additional_output/debugAndroidTest/connected/<device>/
```
