# Spike API contract (Phase 0)

There is one spike Worker (`spikes/worker`, T2) with one Durable Object per user, `UserVault`, addressed by `idFromName(userId)`. Every helper spike (Android T6, extension T7, e2e T8) talks to it through these routes and nothing else.

## Ground rules

- **Spike auth:** `Authorization: Bearer <SPIKE_TOKEN>`, a single shared Worker secret. There is no real auth in Phase 0. Requests without it get 401.
- **Keys:**
  - Keys and plaintext travel **only in JSON request bodies**, never in the URL, query or headers.
  - The Worker never logs a body. `observability` stays off in `wrangler.toml`.
  - The object holds granted keys only in memory, only while it runs the jobs of that grant, and then drops them.
  - **v1 (Phase 0) grants carry category DEKs. v2 grants carry only record keys with an expiry (`crypto.md` §5); Phase 1 uses v2 only.**
- **Base path:** all routes are under `/v1/spike/u/:userId`.
- **Time:** epoch milliseconds (UTC).
- **Errors:** `{"error": "<code>"}` with a 4xx or 5xx status.

## Devices

`POST /devices`

```json
{ "deviceId": "pixel7-1", "platform": "android|chrome-extension|web", "role": "interactive|helper|writer", "fcmToken": "<optional>" }
```

It upserts the device. Helpers with an `fcmToken` receive wake pushes.

## Tasks (the sample encrypted table)

`POST /tasks` creates or updates a task:

```json
{ "id": "t_1", "title": "…", "notes": "…", "amountPaise": 129900, "status": "open", "dueAt": 0,
  "grant": { "keys": { "tasks": "<b64u DEK>" } } }
```

The object stores the task with `id`, `status`, `dueAt`, `createdAt`, `updatedAt` and `seq` in plaintext. It encrypts `title`, `notes` and `amountPaise` as field ciphertexts (`crypto.md` §2) under `dek:tasks:1`.

`POST /tasks/list` decrypts tasks for an interactive device:

```json
{ "grant": { "keys": { "tasks": "<b64u DEK>" } } }
```

`GET /debug/dump` is **for the spike only**. It returns every row of every table **exactly as stored**, with no decryption. AC1 asserts that no canary from `canaries.json` appears in it.

## Job backlog

`POST /jobs` creates a job:

```json
{ "kind": "nightly-summary", "categories": ["tasks"], "dueAt": 0, "notAfter": 0, "coalesceKey": "nightly-summary:2026-12-15" }
```

The `jobs` row is `id`, `kind`, `categories` (JSON array), `dueAt`, `notAfter`, `coalesceKey` (unique while pending), `status`, `attempts`, `leaseUntil`, `resultCode`, `createdAt`, `doneAt`. **It holds no content.** A second job with a pending `coalesceKey` returns the existing job.

**Statuses:**
- `scheduled` → `ready` → `running` → `done`
- `failed` (with `resultCode`)
- `expired` (past `notAfter`)

**Alarm.** The object keeps one alarm set to the earliest `dueAt`. When it fires:
1. Due jobs become `ready`.
2. A content-free FCM data message `{"type":"jobs-ready"}` goes to every helper device that has an `fcmToken`.
3. `wakeSentAt` is recorded.

`GET /jobs/ready` returns `[{ "id", "kind", "categories", "dueAt" }]`, never content.

`POST /jobs/grant` runs ready jobs:

```json
{ "grantId": "<uuid>", "deviceId": "pixel7-1", "keys": { "tasks": "<b64u DEK>" } }
```

- It runs every `ready` job whose `categories` ⊆ the provided keys, in `dueAt` order, then drops the keys.
- It returns `[{ "id", "status", "resultCode" }]`.
- **Idempotent:** a repeated `grantId`, or a grant when nothing is ready, changes nothing and returns the earlier results or `[]`.
- A job needing a category that wasn't granted stays `ready`.

**Job `nightly-summary` (the AC5 sample job)**
1. Decrypt today's tasks.
2. Build a prompt through the PII layer (`spikes/pii`, wired in by T8).
3. Call Claude: `claude-haiku-5-5` in the deployed run, and a fetch mock in tests.
4. Restore the placeholders.
5. Store the summary as a field ciphertext in `summaries` under `dek:tasks:1`.

## Wake measurement (AC4)

`POST /wake-stats` records one wake:

```json
{ "deviceId": "pixel7-1", "jobId": "…", "pushReceivedAt": 0, "grantSentAt": 0, "deviceIdleState": "doze|idle|active", "networkType": "wifi|cell|none" }
```

`GET /wake-stats` returns per-device counts plus p50, p90 and max of `pushReceivedAt - wakeSentAt` and `grantSentAt - wakeSentAt`, along with missed wakes: jobs that were `ready` for more than 30 minutes with no grant.

## Scoped grants (v2, `crypto.md` §5)

v2 runs beside v1 so the 3-day wake measurement keeps working; Phase 1 drops v1.

**Records.** `POST /v2/tasks` stores a task the device already encrypted: `{ "id", "status", "dueAt", "title", "notes", "amountPaise", "rk" }`. Content fields are `f1.` ciphertexts under the row's RK, and `rk` is the RK wrapped by DEK[tasks] (`w1.`). The server never sees plaintext or an unwrapped key. `GET /v2/tasks` returns the rows as stored.

`GET /jobs/:id/manifest` returns `{ "jobId", "kind", "records": [{ "ref": "tasks/t_1", "rk": "w1.…", "dueAt": 0, "updatedAt": 0 }] }`, chosen by the job kind's server-side query and **frozen at the first fetch**, so a grant is checked against the same list the device checked. Jobs are still created with `POST /jobs`.

`POST /v2/jobs/grant`:

```json
{ "grantId": "<uuid>", "deviceId": "pixel7-1", "jobId": "…", "expiresAt": 0,
  "recordKeys": { "tasks/t_1": "<b64u RK>" } }
```

- `expiresAt` must be in the future, at most 10 minutes ahead, and no later than the job's `notAfter`; otherwise 400 `bad-expiry`.
- Every ref must be in the job's manifest; otherwise 400 `ref-not-in-manifest`. A ref the device left out is simply unreadable: the job sees only what it was given.
- The object drops the keys when the job ends or at `expiresAt`, whichever is first. A job still running at expiry fails with `resultCode` `grant-expired`.
- Idempotent on `grantId`, as in v1.
- Output records get a fresh RK sealed to the user's public key (`s1.`).
- Response: `{ "id", "status", "resultCode" }` for the one job. Extra error codes: `job-not-ready`, `no-manifest`, `no-sealing-key`.
- Spike-only helpers: `POST /v2/sealing-key` (the user's public key; Phase 1 registers it with the account) and `GET /v2/summaries`.
