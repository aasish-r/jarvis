# T8 findings: deployed end to end (issue #623)

**Question:** Does it all work deployed, with one real Claude call? (AC5, AC6)

**Answer so far: AC5 yes, deployed. AC6 holds on the request side, deployed. The real Claude reply (S5 step 5 and S8) is blocked:** `LLM_API_KEY` in the repo's `.env` is empty, so the Worker has no `ANTHROPIC_API_KEY`. Everything up to the HTTP call to Anthropic runs in production workerd (see "Deployed PII path" below). Once the owner sets the key, a single command finishes the run (see "To finish").

## What was built

- **`spikes/worker`: PII layer wired in.** `src/pii-summarize.ts` puts `spikes/pii`'s `callClaude` (a workspace dependency, `"pii": "*"`) in front of the `nightly-summary` LLM step. The pipeline is: mask, fail-closed scan, call Anthropic, rehydrate. It is now `UserVault.summarizer` by default.
  - **Per-call record:** `{detectorHitsAfterMask, unresolvedPlaceholders, requestBytes, latencyMs}`, stored in a new `llm_calls` table (migration `0001_llm_calls`) with `id`, `jobId` and `createdAt`. It holds counts only, no content, and is served by the new `GET /llm-calls`. `debug/dump` shows the table too, and the AC1 plaintext allowlist now includes it.
    - `detectorHitsAfterMask` is an independent recount on the exact bytes handed to `fetch`. It counts the never-send detectors plus registry-name hits, over every decoded string and the raw body.
    - `unresolvedPlaceholders` counts `[[…]]` tokens left after rehydration, for example ones the model invented.
    - `requestBytes` is the UTF-8 size of the request body that was sent.
    - `latencyMs` is the wall time of the whole pipeline.
    - A record is also written when the call fails: on an LLM HTTP error, and on a fail-closed block, which gives `resultCode: "pii-blocked"`.
  - **Spike registry:** the synthetic names from `canaries.json` (Rohan Iyer as friend, Priyanka Deshpande as colleague, Kavya as sister, SURESH NAIK as payee). Swiggy, BESCOM, Amazon Pay and Meera are kept in clear. **Phase 1:** build the registry from the user's decrypted contacts inside the grant, so it lives only in memory like the keys.
  - **System prompt:** it describes the placeholder format in words, because a literal `[[` in the masked system prompt would be escaped (pii FINDINGS).
  - **No FCM sender configured:** the alarm skips sending and still records `wakeSentAt`. This is the current deployed state: **FCM sender pending owner approval** (`fcm-sa.json` was absent).
  - **Tests:** `test/pii.test.ts` adds 4 tests, for 27 in total, all passing; `tsc` is clean.
    - The canary task goes in, and the captured Anthropic body contains no `never_send` or `pseudonymise` value, matched case-insensitively and digits-only. It does contain `Goa trip` and the typed placeholders.
    - The stored summary decrypts to the mocked reply with Rohan Iyer, the UPI ID, the card and the PAN restored.
    - The record is `{0, 0, exact body bytes, n}`.
    - An invented `[[P9]]` and an unknown `[[DOC:aadhaar]]` count as 2 unresolved.
    - An LLM 529 still writes a record.
    - With FCM unset, no fetch happens and `wakeSentAt` is set.
- **Coordinator follow-ups (folded in):**
  - wrangler went from 4.124.0 to 4.173.1, and `@cloudflare/vitest-pool-workers` 0.23.0 was replaced by `@cloudflare/vitest-plugin` 1.11.3. Only the import and the tsconfig types changed, and every test passes unchanged.
  - `compatibility_flags: ["webcrypto_modern_algorithms"]` was added to `wrangler.jsonc`. `wrangler deploy` accepted it, and `wrangler versions view` shows it on the live version.
  - The branch was rebased on main (T3). `npm ls undici sharp` now shows only undici 8.13.1 and sharp 0.35.5.
- **`spikes/e2e`:** Node 24 scripts with no dependencies.
  - `s5.mjs` runs S5. It uses a fresh `e2e-<base36 time>` user per run, so it never touches `owner-spike`, which belongs to the Android helper.
  - `s8.mjs` runs S8. It decrypts the stored summary **on the client** with the run's DEK, following crypto.md §2. The server is not asked to decrypt.
  - `lib.mjs` holds the shared helpers.
  - S5 hands `userId` and the throwaway DEK to S8 through a chmod-600 state file next to `spike.properties`. S8 deletes it.

## Deploy facts

| | `jarvis-spike-vault` (spikes/worker) | `jarvis-spike-prf` (spikes/prf) |
| --- | --- | --- |
| URL | https://jarvis-spike-vault.swara-sadhana.workers.dev | https://jarvis-spike-prf.swara-sadhana.workers.dev |
| Bundle | 231.52 KiB / 50.83 KiB gzip (205 KiB before the PII layer) | 723.94 KiB / 133.27 KiB gzip, plus 3 static assets |
| Startup time (wrangler) | 1–2 ms | 33 ms |
| Config | workers.dev only, `preview_urls: false`, observability off, compat flag `webcrypto_modern_algorithms` | workers.dev only, observability off. The only config change was `name`, renamed from `jarvis-prf-spike` to `jarvis-spike-prf` to match the brief. |
| Secrets | `SPIKE_TOKEN` (fresh random 256-bit). `ANTHROPIC_API_KEY` is **unset** (see Blocked). `FCM_SERVICE_ACCOUNT` is **unset** (pending owner approval). | none |

No routes, no custom domains and no rate-limit bindings. The `swaraguru` Worker and its resources were not touched. A request without the token gets 401, and `/` gets 404.

## S5 results (deployed)

| Step | Result |
| --- | --- |
| 1. Canary task stored | PASS |
| 2. Due `nightly-summary` job | PASS |
| 3. The real alarm makes it `ready`; it stays `ready` 5 s later with no grant (`attempts` 0); `wakeSentAt` is recorded with FCM unset; `/jobs/ready` is content-free | PASS |
| 4. A `finance`-only grant gives `[]`, and the job stays `ready` | PASS |
| 5. A `tasks` grant gives `done` with one real Claude call | **BLOCKED.** With no key the job ends `failed / no-llm-key`. With a deliberately invalid placeholder key it ends `failed / llm-401` (see below). |
| 6. A replayed grant returns the same results, the raw dump is byte-identical, and there is no second LLM call | PASS |
| 7. `GET /debug/dump` has no canary (case-insensitive and digits-only) and no DEK | PASS |

The client-side decrypt in `lib.mjs` was checked against the deployed storage: a task's title and notes decrypt locally to the canary values.

### Deployed PII path (AC6, request side)

To prove the masking runs in production workerd and fits the Free plan, I set a throwaway **invalid** `ANTHROPIC_API_KEY` for one S5 run, then deleted it. The Worker masked the canary task, passed the fail-closed scan and sent the request to `api.anthropic.com`, which answered 401. The per-call record was `{"detectorHitsAfterMask":0,"unresolvedPlaceholders":0,"requestBytes":696,"latencyMs":172}`. So the outgoing request, counted inside the Worker on the exact bytes sent, held no detector or registry hit.

## S8 results

**BLOCKED on the real reply.** On the invalid-key run, checks 1–4 pass: the record exists, with 0 detector hits, 0 unresolved placeholders and only count fields. Checks 5–9 (stored summary, client decrypt, names restored, sensible text) need a real Claude reply. The rehydration of a summary is proven with a mocked reply in `worker/test/pii.test.ts`.

## Timings (client wall time from the owner's machine; includes the network round trip)

- First request to a fresh Durable Object (cold: DO creation, migrations, TLS): **1.46 s**.
- Steady requests: p50 **≈ 390 ms**, p90 **≈ 2.1 s**, max **2.6 s** over 13 requests. The spread is network and DO placement, not CPU. Worker startup is 1–2 ms.
- The grant that runs the PII pipeline plus the HTTP call (invalid key): **533 ms** end to end; the in-Worker pipeline took 172 ms wall.
- **Free-plan CPU errors: none** (no 1102 or "exceeded resources") across all runs, including the masking run. CPU time per request was not read from the dashboard: observability is off, and I didn't use `wrangler tail`, because it could expose request headers. The owner can check CPU time in the dashboard's Metrics tab.

## Blocked

1. **Real Claude call (S5 step 5, S8 steps 5–9).** `LLM_API_KEY` in `/home/aasish/code/jarvis/.env` is empty. I briefly set an empty value as the secret, then deleted it.
2. **FCM sender pending owner approval.** `fcm-sa.json` was absent, so `FCM_SERVICE_ACCOUNT` is unset. The Worker skips sending and records `wakeSentAt`.

## To finish (owner)

```sh
cd spikes/worker
# Anthropic key from a secure source, via stdin (never echoed):
npx wrangler secret put ANTHROPIC_API_KEY
cd ..
SPIKE_PROPERTIES=<scratchpad>/fcm/spike.properties npm run e2e -w e2e   # s5 then s8; S8 prints the summary to the terminal only
# Optional, once approved: npx -w worker wrangler secret put FCM_SERVICE_ACCOUNT < fcm-sa.json
```

## Contract notes

- New routes: `GET /llm-calls` and the `llm_calls` table (counts only). Add both to api.md next to T2's extra routes.
- The spike registry is static. AC6's "third-party name" protection is only as good as the registry (see pii FINDINGS: no NER).
