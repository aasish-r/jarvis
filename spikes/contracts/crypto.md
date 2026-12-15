# Crypto contract (Phase 0)

Every spike encrypts, wraps and seals exactly as written here. Encodings:
- `b64u`: base64url without padding.
- `utf8(...)`: UTF-8 bytes.
- `||`: concatenation.
- `len32(x)`: 4-byte big-endian length of `x`.

The crypto follows Modern Web Guidance's `client-side-encryption` guide: AEAD, fresh 12-byte IVs, pinned suites, and header and capsule bound into the AAD.

## 1. Key hierarchy

| Key | What it is | Where it lives |
| --- | --- | --- |
| **AMK**: account master key | 32 random bytes per user | Only on devices, as a non-extractable key where the platform allows it. The server stores it only wrapped. |
| **DEK[c]**: data key per category | 32 random bytes. `c` ∈ `tasks`, `journal`, `health`, `finance`, `memory` | Only on devices. The server stores it wrapped by the AMK. **It never leaves a device unwrapped, not even in a grant.** |
| **RK**: record key | 32 random bytes per record (row). `wrappedKeyId` = `rk:<table>:<rowId>` | Stored next to its row, wrapped by DEK[c] (`w1.`). A record the server creates while running a job has its RK sealed to the user's public key instead (`s1.`, §3) until a device re-wraps it. The only key a server ever holds, and only inside a grant (§5). |
| **Sealing key pair** | One `MLKEM768-X25519` KEM key pair per user | Private key only on devices. The public key is on the server, so writer-only devices and the server can seal to the user. |

`keyId` is the string `<kind>:<category or "amk">:<version>`, for example `dek:tasks:1`.

### Wrapping a key

Wrapping uses AES-256-GCM. The KEK is the AMK, a PRF-derived key, or the recovery key.

- IV: 12 random bytes.
- AAD: `utf8("jarvis-wrap-v1|" + userId + "|" + wrappedKeyId + "|" + kekId)`.
- Stored as: `"w1." + kekId + "." + b64u(iv) + "." + b64u(ciphertext||tag)`.

### KEK from a passkey (PRF)

- PRF eval input (`first`): `utf8("jarvis-prf-v1")` hashed with SHA-256. It is a fixed salt per app, so every synced copy of the passkey gives the same output.
- KEK = HKDF-SHA-256(IKM = PRF output, salt = `utf8("jarvis-prf-kek")`, info = `utf8("amk-wrap|" + b64u(credentialId))`), giving 256 bits for AES-GCM.
- The server never receives the PRF output or the KEK. It stores only `w1.` strings and the credential id.

## 2. Field encryption at rest (Durable Object rows)

- Algorithm (Phase 0 v1): AES-256-GCM with DEK[c], where c is the column's category.
- **Phase 1 (v2):** AES-256-GCM with the row's RK, `keyId` = `rk:<table>:<rowId>:1`. Rows never share a data key, so a key that opens one row opens nothing else.
- IV: 12 random bytes, fresh for every write.
- AAD: `utf8("jarvis-field-v1|" + table + "|" + rowId + "|" + column + "|" + keyId)`. A ciphertext moved to another row or column fails to decrypt.
- Stored as TEXT: `"f1." + keyId + "." + b64u(iv) + "." + b64u(ciphertext||tag)`.
- Plaintext columns are limited to ids, foreign keys, created/updated/due timestamps, status enums and `seq`. Everything else is a field ciphertext, **amounts included**.

## 3. Sealed envelope (encrypt to the user's public key)

Writer-only devices (extension, Android background uploads) and the server use this to hand data to the user without being able to read it.

**Suite allowlist.** These are the only values accepted in the header:

| suite | KEM | KDF | AEAD |
| --- | --- | --- | --- |
| `mlkem768-x25519-hkdf-sha384-chacha20poly1305` | `MLKEM768-X25519` | HKDF-SHA-384 | ChaCha20-Poly1305 |
| `mlkem768-x25519-hkdf-sha384-aes256gcm` | `MLKEM768-X25519` | HKDF-SHA-384 | AES-256-GCM |

No classical-only suite is allowed: **never downgrade silently.**

1. Each runtime uses native WebCrypto/JCA support when it has it. Otherwise it uses a vetted library that implements **the same KEM byte for byte**, such as `@noble/post-quantum` or BouncyCastle. If neither exists, it fails closed.
2. **Confirmed by T3: WebCrypto's `MLKEM768-X25519` is X-Wing** (draft-connolly-cfrg-xwing-kem: SHA3-256 over `ss_M || ss_X || ct_X || pk_X || "\.//^\"`). Keys are the 32-byte X-Wing seed (`raw-seed`) and the 1216-byte public key (`raw-public`); capsules are 1120 bytes and shared secrets 32 bytes. In workerd 2026-12-08, Chromium 160 and Node 24, a key imported from one `raw-seed` gives the same public key as `@noble/post-quantum`'s `ml_kem768_x25519` and BouncyCastle 1.87's `XWing*`, and capsules decapsulate across native, noble and BouncyCastle in both directions. Fallbacks: `@noble/post-quantum` `ml_kem768_x25519` (TS) and BouncyCastle `org.bouncycastle.pqc.crypto.xwing` (Android, which has Conscrypt `XWING` keys but no public raw KEM API). **The test vectors are the source of truth.**

**Seal**
1. `protectedHeaderBytes = utf8(JSON {"version":1,"suite":<suite>,"keyId":<recipient keyId>})`. The bytes are sent exactly as produced and never re-serialized.
2. `(sharedSecret, capsule) = Encapsulate(recipientPublicKey)`.
3. `aad = len32(header) || header || len32(capsule) || capsule || extraAad`. `extraAad` is the caller's metadata, for example `utf8("jarvis-seal-v1|" + userId + "|" + purpose)`.
4. `key = HKDF-SHA-384(IKM = sharedSecret, salt = empty, info = aad)`, giving a 256-bit AEAD key.
5. `iv` = 12 random bytes; `ct = AEAD(key, iv, plaintext, AAD = aad)`.
6. Wire JSON: `{"h": b64u(header), "c": b64u(capsule), "iv": b64u(iv), "ct": b64u(ct)}`.

**Open:** parse the header, check `version`, `suite` and `keyId` against the allowlist and the pinned recipient record, then decapsulate. Rebuild the same `aad`, derive the key and decrypt. Any mismatch throws.

## 4. Test vectors (`contracts/vectors/`)

Shared vectors prove that TypeScript (workerd, Chrome) and Kotlin (Android) agree. They are JSON files, one array per file.

`field.json` holds deterministic AES-GCM vectors:
```json
{ "dek": "<b64u 32B>", "keyId": "dek:tasks:1", "table": "tasks", "rowId": "t_1", "column": "title",
  "iv": "<b64u 12B>", "plaintext": "<utf8 string>", "stored": "f1.dek:tasks:1.<iv>.<ct>" }
```
`wrap.json` has the same shape for wrapping: `kek`, `kekId`, `userId`, `wrappedKeyId`, `iv`, `key`, `stored`.

`seal.json` holds round-trip vectors. Encapsulation is randomised, so these vectors fix the recipient and check that each runtime **opens** what the others sealed:
```json
{ "suite": "...", "recipientSeed": "<b64u raw-seed>", "recipientPublic": "<b64u raw-public>", "keyId": "seal:amk:1",
  "extraAad": "<b64u>", "plaintext": "<utf8>", "sealedBy": "workerd|chromium|android", "envelope": { "h": "", "c": "", "iv": "", "ct": "" } }
```
T3 generates the first vectors. Every implementation must pass all of them in CI or on the device.

## 5. Scoped grants (Phase 1 design, owner decision 2026-12-15)

The owner's rule: **a device never sends a real key (AMK or DEK) to the server.** To run a job, it sends only short-lived keys that open the records that one job needs.

1. **Interactive use sends no keys.** Devices fetch ciphertext and decrypt locally; writes are encrypted on the device. The v1 `grant` field on `/tasks` and `/tasks/list` goes away.
2. **A job asks for records, not categories.** `GET /jobs/:id/manifest` lists the record refs the job wants (`<table>/<rowId>`), chosen from plaintext metadata, with each record's wrapped RK.
3. **The device is the policy check.** Each job kind has a fixed policy compiled into the clients: allowed tables, a time window and a maximum record count (for example, `nightly-summary`: `tasks` due or updated in the last 48 hours, at most 500). A manifest outside the policy is refused and logged; the server can't widen its own access by asking for more.
4. **The device unwraps locally** and sends only those RKs, with `expiresAt` no later than 10 minutes ahead and never past the job's `notAfter`.
5. **The server holds RKs only in memory**, keyed by grant. It drops them when the job ends or at `expiresAt`, whichever comes first (an alarm backs this up), refuses any use after expiry, and never writes them to storage or logs.
6. **Writes need no grant.** New records the server creates (summaries, ledger rows) get a fresh RK sealed to the user's public key, so the server can't read them back once the job ends.

What this buys: a leaked or kept grant opens only the records it named, never other or future data, and dies within minutes under an honest server. What it can't do: stop a malicious operator from copying keys during a grant. TTL is enforced by the server's code, not by cryptography; the scope is what limits the damage. That matches the accepted threat model (leaks and casual operator access, no TEE).

Known residual: Gmail ingestion stays as-is in v1, so a `gmail-sync` grant opens the record holding the Google refresh token, a long-lived credential. A later slice should have the Android helper mint a one-hour Google access token instead.

### Formats settled by T12

- **Stored sealed key:** `"s1." + h + "." + c + "." + iv + "." + ct`: §3's wire fields in order, all b64u. Suite `mlkem768-x25519-hkdf-sha384-aes256gcm` when writing; openers accept both allowlisted suites.
- **Seal binding for a record key:** `extraAad = utf8("jarvis-seal-v1|" + userId + "|rk:<table>:<rowId>")`, so a sealed RK can't be moved to another row. Recipient keyId is `seal:user:1` in Phase 1 (the spike and vectors use `seal:amk:1`).
- **keyId grammar v2:** `^(dek|seal|amk|prf|recovery):[a-z]+:[0-9]+$` for account keys, and `^rk:[a-z_]+:[A-Za-z0-9_-]{1,100}(:[0-9]+)?$` for record keys. Row ids are therefore limited to `[A-Za-z0-9_-]{1,100}`. T3's `checkKeyId` and the Android and extension parsers must accept both forms.
- **Time window is soft:** a record's `dueAt`/`updatedAt` in the manifest are server-kept plaintext, so the device's window check trusts the server. The table allowlist and the record count are the hard limits.
- **Helpers need the sealing private key** to read server-made records (and the wake probe). A helper whose DEK sits in StrongBox (about 35 ms per operation) must unwrap RKs from an in-memory or TEE copy, or a 500-record job costs about 17 s.
- **Open:** a route for a device to re-wrap `s1.` RKs as `w1.` under DEK[c].
