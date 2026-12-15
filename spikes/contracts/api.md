# Spike API contract (Phase 0)

There is one spike Worker (`spikes/worker`, T2) with one Durable Object per user, `UserVault`, addressed by `idFromName(userId)`. Every helper spike (Android T6, extension T7, e2e T8) talks to it through these routes and nothing else.

## Ground rules

- **Spike auth:** `Authorization: Bearer <SPIKE_TOKEN>`, a single shared Worker secret. There is no real auth in Phase 0. Requests without it get 401.
- **Keys:**
  - Keys and plaintext travel **only in JSON request bodies**, never in the URL, query or headers.
  - The Worker never logs a body. `observability` stays off in `wrangler.toml`.
  - The object holds granted keys only in memory, only while it runs the jobs of that grant, and then drops them.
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
