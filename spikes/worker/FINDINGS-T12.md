# T12 findings: scoped grants, devices never send a real key (issue #623)

**Question:** Can the vault run background jobs when a device sends only short-lived per-record keys (RKs), never the AMK or a category DEK? (`crypto.md` §1, §2 v2, §5; `api.md` "Scoped grants (v2)")

**Answer: yes.** v2 runs beside v1 in the same Durable Object. All of it runs locally in workerd under `@cloudflare/vitest-plugin`. Nothing was deployed. The deployed v1 (the 3-day wake measurement) is untouched: the v1 routes and the cron are unchanged, and the 29 v1 tests still pass without edits (44 tests in total now).

## What is proven (`test/scoped-grants.test.ts`, `test/perf-v2.test.ts`)

| Claim | How it is tested |
| --- | --- |
| **No real key leaves the device.** A full v2 flow (register the sealing key, write 3 tasks, read them back, fetch the manifest, grant, read the summary) sends 5 request bodies. None contains the DEK, the AMK or the sealing seed, in b64u, base64 or hex. The outgoing Claude request doesn't contain them either. The grant carries exactly the manifest's refs, each a 32-byte RK. | "no request body … contains the DEK" |
| The server refuses a v2 body that carries `grant`/`keys` (`400 no-keys-in-v2`) and a content field that isn't an `f1.` ciphertext under that row's `rk:tasks:<id>:1` (`400 bad-title`). | "the server refuses a v2 body that carries keys" |
| **A grant opens only its rows.** Three canary tasks: A (`canaries.sample_task`), B (in the manifest, but the device leaves it out of the grant) and C (aged 72 h, so outside the 48 h window). The manifest holds only A and B. The device grants only A. The Claude request has no B or C canary, and the stored summary (Claude echoes the masked prompt, and the PII layer rehydrates it) contains every A canary and no B or C canary. | "the manifest follows the 48 h window …" |
| **`ref-not-in-manifest`.** A grant with A plus C (the device unwrapped C itself), or with `journal/j_1`, gets 400. No keys are held, the job stays `ready`, and the refused `grantId` isn't recorded, so a valid retry with it succeeds. | "ref-not-in-manifest …" |
| **The device is the policy check.** `checkManifest` accepts 500 in-window `tasks` refs. It refuses 501 refs, another table (`journal`), out-of-window records, duplicates, malformed refs, an unknown kind, a mismatched job, and a `tasks` ref in a `wake-probe` manifest. Against a real object whose frozen manifest was rewritten to 501 refs, or to include `probes/p_wake` in a nightly-summary, the device refuses and logs it, and **sends no grant at all**. With 501 in-window tasks the honest server query stops at 500. | "device-side policy" (2 tests) |
| **`bad-expiry`.** Past, `now - 1`, more than 10 min ahead, past the job's `notAfter` (7 min), a string and `null` all get 400 with no keys held. A 6-min expiry then works. | "bad-expiry …" |
| **Keys are dropped at job end.** From inside the summarizer, `keyStoreSizeForTest()` is `{grants:1, keys:2}`; after the grant it is `{0, 0}`. | "keys are held only while the job runs" |
| **Keys are dropped at `expiresAt` even if no job ran.** A grant admitted with no job run (`admitGrantForTest`) is dropped by its timer. With the timer removed, the object's alarm is set to exactly `expiresAt` and drops the keys on its own. | "keys are dropped at expiresAt even if no job ran …" |
| **Use after expiry fails.** The summarizer hangs past `expiresAt`. The keys are gone *while the job is still inside its LLM call*. The job ends `failed`/`grant-expired` and stores no summary. Re-sending the same RKs under a new `grantId` gets `409 job-not-ready`. | "a job still running at expiresAt …" |
| **Server-created records.** The summary is `f1.rk:summaries:<id>:1.…`, and its RK is `s1.…` (sealed to the user's public key, 1120-byte capsule). The raw `/debug/dump` contains no canary from `canaries.json` or the B/C tasks, no device key, none of the granted RKs, and not the summary's own RK. No v1 `summaries` row is written. The device opens the summary with its sealing private key. `job_manifests` holds ids only. | "the summary is stored under a fresh RK sealed to the user …" |
| **The `s1.` opener matches crypto.md §3.** It opens all 18 shared seal vectors (workerd, Chromium and Android sealed, both suites) and rejects a wrong `extraAad`. | "the s1. opener follows crypto.md §3" |
| **wake-probe.** Without a sealing key, the manifest gives `409 no-sealing-key`. Otherwise the first manifest creates one probe record (`probes/p_wake`, fixed body, RK sealed to the user). The device opens it, the policy allows `probes` with at most 1 record, the grant decrypts it, and the result is `ok` with no Claude call. A second probe job reuses the record. | "wake-probe …" |
| **Replaying a `grantId` changes nothing.** It returns the same result, even with different keys and a bad `expiresAt`. The dump stays byte-identical, there is still 1 Claude call, and no keys are held. | "replaying a grantId …" |

## Numbers (workerd, local; `test/perf-v2.test.ts`, 3+ runs)

These are wall-time upper bounds on a shared container, with a 1 ms clock. The Free plan caps CPU at 10 ms per request.

| | Value |
| --- | --- |
| Grant body, 500 refs (38-char row ids) | **46.7 KB** (about 93 B per ref) |
| Manifest, 500 records (`w1.` RK + times) | 103.6 KB |
| Device: unwrap 100 RKs (AES-GCM under DEK, software key) | **1.0–1.8 ms** |
| Server: import 500 RKs | 3–4 ms (median) |
| Server: decrypt 500 rows × 3 fields (1500 AES-GCM ops) | **13–18 ms** (median; max 34) |
| Server: seal one output RK (native X-Wing + HKDF-SHA-384 + AES-GCM) | 0.16–0.2 ms |
| PII mask + mocked Claude + rehydrate over 500 tasks | 66–78 ms |
| Whole 500-record grant request (Claude mocked) | 180–240 ms |

**CPU limit:** on the Free plan's 10 ms, a 500-record nightly-summary **does not fit**: the crypto alone is about 17–22 ms, and the PII layer is much more. At 3 fields per row, the crypto fits up to roughly 200–250 rows. This doesn't change T2's conclusion: bulk jobs need the Paid plan, or one ciphertext per row (one decrypt plus one import per row is about 2× cheaper). Small grants (a wake probe, tens of rows) are far below the cap. Per-RK `importKey` costs about 7 µs, so per-record keys add only about 25% to the decrypt cost.

## Choices I made (spec gaps; please confirm or amend the contracts)

1. **`s1.` storage format isn't defined.** crypto.md §1 names `s1.` but §3 only defines the wire JSON. I used `"s1." + h + "." + c + "." + iv + "." + ct` (§3's fields in order, all b64u). The suite is `mlkem768-x25519-hkdf-sha384-aes256gcm` (native everywhere). The opener accepts both allowlisted suites.
2. **Seal `extraAad` and recipient `keyId` for RKs aren't defined.** I used `utf8("jarvis-seal-v1|" + userId + "|" + wrappedKeyId)`, which binds the envelope to the user and to `rk:<table>:<rowId>` so a sealed RK can't be moved to another row. The recipient keyId is `seal:amk:1`, as in the vectors. The name is odd for a sealing key; maybe `seal:user:1`. The server gets `userId` from `ctx.id.name` (it works for `idFromName` objects).
3. **Row ids must be restricted.** An RK's keyId embeds the row id (`rk:tasks:<rowId>:1`), and `f1.`/`w1.` split on `.`. I enforce `^[A-Za-z0-9_-]{1,100}$` for v2 rows. **T3's `checkKeyId` (`^[a-z]+:[a-z]+:[0-9]+$`) rejects every RK id** (`rk:tasks:t_1`, 4-part `rk:tasks:t_1:1`), so the crypto spike, the Android and the extension code need a v2 keyId grammar.
4. **Manifest records carry `dueAt` and `updatedAt` for tasks** (additive to api.md's `{ref, rk}`). Without them the device can't check the time window without fetching every row. **Caveat for the ADR:** these timestamps are server-maintained plaintext, so a dishonest server could lie about them. The table and the count are hard limits on the device. The window is only as honest as the metadata, unless the timestamps are bound into the row's AAD and the device verifies them.
5. **Manifests are frozen** at the first `GET /jobs/:id/manifest` (`job_manifests` table, refs only). The grant is checked against the manifest the device saw, not one recomputed later.
6. **v2 job creation** reuses `POST /jobs`. v2 ignores `categories`. A v1 DEK grant could still run the same job through the v1 path until v1 is removed.
7. **v2 grant response and errors** aren't specified. The response is a single `{id, status, resultCode}` (v1 returns an array). A replay while still running returns `status: "running"`. New error codes: `404 no-such-job`, `409 no-manifest`, `409 job-not-ready`, `409 job-not-pending`, `409 no-sealing-key`, `400 bad-record-keys`, `400 bad-keys`, `400 no-keys-in-v2`, and `400 bad-rk`/`bad-<field>` on `/v2/tasks`.
8. **"Dropped at `expiresAt` even if no job ran"** can't happen through the HTTP API, because a v2 grant runs its job inline in the same request. Keys are therefore always dropped at job end or at expiry, whichever comes first. The no-job case is exercised through the test-only `admitGrantForTest`, which uses the same admit path. The mid-run expiry test covers the real-world case.
9. **The user's public key** goes through a spike-only `POST /v2/sealing-key {keyId, publicKey}` and is stored in the object's KV storage (`_cf_KV`, which the dump skips; it is a public key). Phase 1 registers it with the account.
10. **Extra routes:** `GET /v2/summaries` (rows as stored, for the device to open) and `POST /v2/sealing-key`.
11. **`/debug/dump` leaves out the new tables while they are empty**, so v1's AC1 table allowlist test passes unchanged. Non-empty v2 tables are dumped raw.
12. **Re-wrapping `s1.` RKs to `w1.`** ("until a device re-wraps it", §1) has no route yet and isn't implemented.

## For the ADR

- **The rule holds with a cheap mechanism:** the server never needs a DEK. Per-record keys cost about 7 µs each to import, and a 500-ref grant is about 47 KB.
- **Expiry is enforced in code, in three places:** a per-grant timer, a DO alarm at the earliest live `expiresAt` (in-memory only, so if the object is evicted the keys are gone anyway), and a check on every key use, so a job running past expiry fails `grant-expired` and writes nothing. As §5 says, it isn't cryptographic, but the scope limits what a kept grant opens.
- **The device policy is the real limit.** The server can't widen a manifest (tested with a tampered `job_manifests` row): table and count are hard limits; the time window rests on server metadata (gap 4).
- **Android key placement matters.** T3 measured StrongBox AES at about 35 ms per operation. If DEK[tasks] lives in StrongBox, unwrapping 500 RKs takes about 17 s per job, about 1.9 s in TEE, and about 5–9 ms in software (measured here). The helper should unwrap the DEK into memory for the grant (or use TEE) and keep StrongBox for the AMK.
- **Helpers need the sealing private key** for `wake-probe` (its RK is sealed) and to read server-created summaries. Writer-only devices still need only the public key.
- **JS can't zero strings,** as T2 found. The b64u RKs are deleted from the parsed body right after import, the raw bytes are zeroed, the keys are non-extractable, and the map is cleared in a `finally`/at expiry.
