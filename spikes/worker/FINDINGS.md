# T2 findings: Vault Worker (issue #623)

**Question:** Can a per-user Durable Object store only ciphertext and run a job backlog that waits for a device grant? (AC1, the backlog half of AC5)

**Answer: yes.** All of it runs in workerd under `@cloudflare/vitest-pool-workers` (miniflare `5.20260815.0-alpha`, workerd `2026-08-15`). 23 tests pass, and repeated runs are stable. Nothing was deployed; T8 deploys.

## What is proven (tests in `test/`)

| Claim | Test |
| --- | --- |
| **AC1.** `canaries.json` → `sample_task` saved through `POST /tasks`. `GET /debug/dump` (every table, raw) contains no canary string from `never_send` or `pseudonymise`, no full title or notes, no title/notes phrases, not the amount's digits (`1299000`) and not the DEK. Every column outside a per-table plaintext allowlist matches `^f1\.dek:tasks:1\.<16-char iv>\.<ct>$`. | `storage.test.ts` › AC1 |
| A round trip through `POST /tasks/list` returns the original values. A fresh IV is used per write. A wrong key gives `decrypt-failed`, and a missing key gives `403 missing-key-tasks`. | `storage.test.ts` |
| **Tampering.** A ciphertext moved to another row, or to another column of the same row, fails to decrypt (the AAD binds table, row, column and keyId). | `storage.test.ts` › tampering |
| Spike auth: no token or a wrong token gives 401. A query string gives 400, so keys cannot ride in a URL. One object per user. | `storage.test.ts` |
| `coalesceKey` is unique while a job is pending. A duplicate returns the existing job, enforced by a partial unique index plus a check. | `backlog.test.ts` |
| There is one alarm, at the earliest `dueAt` (or the earliest `notAfter + 1` if that comes first). | `backlog.test.ts` |
| **AC5: no helper online.** A due job becomes `ready` and stays `ready` across later alarms. No push is attempted. | `backlog.test.ts` |
| **AC5: one wake per helper.** With 2 helpers that have tokens, 1 helper without a token and 1 interactive device with a token, an alarm that promotes 2 jobs sends exactly 2 FCM messages, one per helper with a token. Each body is exactly `{message:{token, data:{type:"jobs-ready"}, android:{priority:"high"}}}`, with no notification block. There is one OAuth exchange, and its JWT is RS256 with the FCM scope and verifies against the service account's public key. `wakeSentAt` is recorded. A later alarm with nothing newly due sends nothing. | `backlog.test.ts` |
| **AC5: category scoping.** A `finance`-only grant runs nothing (`[]`), and the `tasks` job stays `ready`. A `tasks` grant runs it to `done` (`attempts=1`, `resultCode=ok`). A job needing `tasks` and `finance` stays `ready` under a `tasks` grant. Jobs run in `dueAt` order. | `backlog.test.ts` › grants |
| **AC5: idempotency.** Repeating a `grantId` returns the same results, makes no new Claude call and leaves the raw dump byte-identical. A new grant with nothing ready returns `[]`. Two concurrent grants run a job once. A malformed key releases the claimed jobs and forgets the `grantId`, so the device can retry. | `backlog.test.ts` › grants |
| **AC5: keys dropped.** The test-only hook `keyStoreSizeForTest()` reports `{grants:1, keys:1}` from inside the summarizer while the grant runs, and `{grants:0, keys:0}` after every grant, failed job, bad key or `/tasks` request. | `backlog.test.ts` › grants |
| **nightly-summary.** It decrypts the tasks and makes exactly one POST to `https://api.anthropic.com/v1/messages` with `model: "claude-haiku-5-5"` and the key from `ANTHROPIC_API_KEY` (mocked). The summary is stored as `f1.dek:tasks:1.…` in `summaries` and is readable only with the key. An LLM 529 gives `failed` with `resultCode: "llm-529"`. | `backlog.test.ts` › grants |
| **Expiry.** A job past `notAfter` ends `expired`, both before it becomes ready and after it was ready with no grant (these tests use real miniflare alarms, not the test trigger). | `backlog.test.ts` |
| **Wake stats.** Per-device counts with p50, p90 and max (nearest rank) of `pushReceivedAt - wakeSentAt` and `grantSentAt - wakeSentAt`. Missed wakes are jobs that were `ready` for more than 30 minutes before a grant (or until now). | `wake-stats.test.ts` |

`wrangler deploy --dry-run` bundles to **205 KiB (42.6 KiB gzip)** with `observability.enabled = false`.

## Query layer: Drizzle works (open ADR question)

`drizzle-orm@0.45.4` with `drizzle-orm/durable-sqlite` and its `migrate()` inside `blockConcurrencyWhile` worked first time and is used for every query. Notes:
- The migrator runs synchronously inside `storage.transactionSync` and keeps its state in `__drizzle_migrations`.
- I hand-wrote `src/migrations.ts` in the `{journal, migrations}` shape that `drizzle-kit generate` emits, so the spike needs no `.sql` module rule. **Phase 1 should use drizzle-kit** so the schema and the migrations cannot drift.
- Partial unique indexes (`WHERE status IN (…)`), `onConflictDoUpdate` and `returning()` all work through the DO driver.
- Raw `ctx.storage.sql` was still the simpler tool in three places: the debug dump over `sqlite_master`, the alarm's `min()` subqueries, and test tampering. Mixing the two is fine.
- **Recommendation:** use Drizzle in Phase 1.

## Measured: CPU cost of field crypto (Free plan caps CPU at 10 ms per request)

`test/perf.test.ts` takes 200 tasks × 3 encrypted columns = 600 AES-256-GCM operations in each direction, inside workerd, timed with `performance.now()` deltas. It ran 15 rounds per run, and the table below covers 3 runs:

| | encrypt 600 fields | decrypt 600 fields |
| --- | --- | --- |
| first (cold) round | 8–12 ms | 10–11 ms |
| warm median | 5–8 ms | 5–9 ms |
| warm max | 8–11 ms | 7–9 ms |

Caveats:
- workerd's clock has 1 ms resolution, and these numbers are wall time on a shared cloud container, which is an upper bound on CPU.
- Either direction alone for 200 tasks sits at roughly **5–10 ms, right at the Free-plan cap**. Encrypting and decrypting 200 tasks in one request would exceed it.
- That makes the per-request cost about **10–15 µs per field**.
- **Implications:**
  - Small requests (one task write, a few dozen rows) are far below the cap.
  - Bulk decrypts (a 200-task nightly summary, a full list) need the Paid plan (30 s CPU by default) or pagination.
  - Per the issue, this is "re-run on Paid", not a failure.
  - Phase 1 should batch fields per row (one ciphertext per row per category instead of one per column) if the cap matters. That cuts AES calls by 3× for tasks.

## Contract gaps and proposed fixes (I did not diverge silently)

1. **Extra plaintext columns.**
   - `crypto.md` §2 limits plaintext to ids, foreign keys, timestamps, status enums and `seq`. `api.md` itself requires job metadata (`kind`, `categories`, `coalesceKey`, `resultCode`, `attempts`), and device routing needs `platform`, `role` and `fcmToken`.
   - **Fix:** amend §2 to list "job and device routing metadata, which must carry no user content" as allowed plaintext.
   - `coalesceKey` is caller-chosen, so the contract should say it must not carry content (e.g. `nightly-summary:<date>` is fine).
2. **Extra job columns.**
   - `readyAt`, `wakeSentAt` and `grantedAt` (timestamps) were added to `jobs`. api.md says `wakeSentAt` "is recorded" but not where, and missed-wake reporting needs `readyAt`/`grantedAt`.
   - A `grants` table holds `grantId → results` for idempotency, and `wake_stats` holds AC4 records.
   - **Fix:** list these in api.md.
3. **Extra routes** (not in api.md; helpers and T8 need them):
   - `GET /jobs`: all job metadata, never content.
   - `POST /summaries/list` with `{grant:{keys:{tasks}}}`: decrypts summaries.
   - **Fix:** add both to api.md.
4. **`wrangler.toml` vs `wrangler.jsonc`.** api.md says `wrangler.toml`; the brief says `wrangler.jsonc`. I used `wrangler.jsonc` (`observability.enabled = false`). **Fix:** change api.md to say "wrangler config".
5. **`notAfter: 0` and `dueAt: 0`.** The examples use `0` as placeholders. I treat `notAfter` of `0` or `null` as "no expiry", and a missing `dueAt` as `0` (due now). **Fix:** state this in api.md.
6. **"Today's tasks" for `nightly-summary`** is undefined. I used open tasks with `dueAt` before the end of the job's UTC day, which includes overdue and undated (`dueAt` 0) tasks. Phase 1 needs the user's time zone for this.
7. **PII step.**
   - `summarize(tasks, deps)` sits behind the `Summarizer` type (`src/summarize.ts`), and `UserVault.summarizer` and `UserVault.fetchImpl` can be replaced. T8 can wrap the PII layer there.
   - The current prompt contains raw task text, which the test asserts. That is expected until T8 wires `spikes/pii`.
8. **Key status.** JS cannot zero strings. The b64u DEK strings are deleted from the parsed body right after import, and the raw bytes are zeroed after `importKey` (keys are imported non-extractable). The `CryptoKey` objects are removed from the key map in a `finally`. After that, garbage collection decides when memory is reclaimed. **This is the strongest guarantee a Worker can give; record it in the ADR.**
9. **Grant concurrency.**
   - DO input gates open during `await fetch(...)`, so a second grant can interleave with a running one.
   - Two measures keep this safe: the grant row is written before any await, and jobs are claimed as `running` with a 5-minute lease before the LLM call. Each grant keeps its own key map.
   - A crash mid-run leaves `running`; the next sweep returns expired leases to `ready`.

## Cloudflare limits and tooling notes

- **Tooling renames:**
  - `@cloudflare/vitest-pool-workers` is **deprecated and renamed to `@cloudflare/vitest-plugin`**. 0.23.0 works, as the brief asked; Phase 1 should start on `@cloudflare/vitest-plugin`.
  - Its config API is now the `cloudflareTest()` Vite plugin, which replaces `defineWorkersConfig`.
  - It does not export `fetchMock`, so outbound calls are mocked through an injectable `fetchImpl` on the object.
- **Alarms in tests:**
  - Miniflare fires real alarms: an alarm set in the past runs immediately, so `runDurableObjectAlarm()` then returns `false`.
  - Deterministic tests create jobs due in an hour, then shift `dueAt` back in SQL before triggering the alarm.
- **Wall time:** `performance.now()` moves only in 1 ms steps across I/O. Sub-millisecond CPU cannot be measured in workerd; the Cloudflare dashboard's CPU time is the real check (T8).
- **Not tested here:** a real FCM send, OAuth against Google, and a real Claude call. T6 and T8 do these against the deployed Worker.

## Files

- `src/index.ts`: auth and routing to `UserVault` by `idFromName(userId)`.
- `src/vault.ts`: the Durable Object (tasks, jobs, alarm, grant, summaries, wake stats, debug dump, key store and its test hook).
- `src/crypto.ts`: field encryption (crypto.md §2).
- `src/fcm.ts`: RS256 JWT, OAuth exchange and FCM v1 send.
- `src/summarize.ts`: the `Summarizer` interface and the Anthropic call.
- `src/schema.ts`, `src/migrations.ts`: Drizzle schema and migration bundle.
- `src/stats.ts`: percentiles.
- Secrets: `SPIKE_TOKEN`, `FCM_SERVICE_ACCOUNT` and `ANTHROPIC_API_KEY`, set via `wrangler secret put` or a gitignored `.dev.vars`. Tests generate a throwaway RSA key per run. <!-- pragma: allowlist secret -->
