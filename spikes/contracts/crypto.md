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
| **DEK[c]**: data key per category | 32 random bytes. `c` ∈ `tasks`, `journal`, `health`, `finance`, `memory` | The server stores it wrapped by the AMK. A device sends it in plaintext **only inside a grant** (see `api.md`). |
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

- Algorithm: AES-256-GCM with DEK[c], where c is the column's category.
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
