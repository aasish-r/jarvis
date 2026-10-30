# Finance domain

Money is the owner's personal ledger and the one trustworthy answer to "how much can I spend before
payday?". This README is the living record of what the domain does; update it when behaviour changes.
The architecture and capture decisions are [ADR-0054](../../../../docs/adr/0054-finance-is-a-jarvis-domain.md)
and [ADR-0055](../../../../docs/adr/0055-money-capture-is-evidence-first-and-human-reviewed.md).

## Files

- `models.py` — `FinanceAccount` (bank money on hand or credit-card dues), `FinanceHead` (an
  owner-defined spending Head), `FinanceTransaction` (the Expense primitive and the only ledger row),
  `FinanceTaskBudget` (the optional Planned cost of a task), `FinanceBill` (a known upcoming charge) and
  `FinanceSettings` (payday day + buffer). Constants for the allowed vocabularies and the eight default
  Heads live here too.
- `windows.py` — pure date arithmetic: the payday window (strictly after the user-local today, clamped
  to month length), month spans and a Bill's one occurrence inside the window. No DB and no clock, so
  every boundary is unit-tested on its own.
- `money.py` — the one rupee ⇄ paise conversion (integer minor units) and Indian-grouped formatting for
  Assistant prose.
- `schemas.py` — Pydantic wire models and serializers (amounts on the wire are paise; the Assistant
  capability layer accepts rupees and converts once).
- `service.py` — every read and write: accounts, Heads (lazy seed), Expenses (My share, One-off,
  refunds, soft delete/restore), Bills, settings, spending/trends and the itemised Available read. All
  task access goes through `core/cross_domain_reads.py`; finance never imports a tasks service.
- `router.py` — the owner-scoped HTTP surface at `/api/finance`.
- `capture/` — the evidence-first capture pipeline (ADR-0055): `models.py` (mail connection,
  import cursor, immutable source record, review candidate), `crypto.py` (Fernet/HKDF for the refresh
  token and raw bodies), `mail_client.py` (the only Gmail boundary; OAuth + history-cursor read),
  `parsers.py` (versioned allowlisted sender/template registry for email **and** Android
  notification/SMS templates, classification, deterministic Head suggestion), `pipeline.py`
  (store → parse → match → auto-post/stage; review accept/ignore; shared by Gmail and device captures),
  `service.py` (connection lifecycle, capped sync pass, device batch ingest, review read surface) and
  `router.py` (`/api/finance/mail`, `/api/finance/device/ingest`, `/api/finance/review`,
  `/auth/google/finance/callback`).
- Capabilities live beside the other Assistant surfaces in `backend/app/ai/capabilities/finance.py`;
  View Component specs for `finance.overview` and `finance.trends` are in
  `backend/app/ai/capabilities/views.py`.

## The ledger contract

- **An Expense stores the total paid and My share.** `amount_minor` is the whole bill;
  `my_share_minor` is the owner's part and defaults to it. Spending, trends and Actual cost aggregate
  **My share only** — paying ₹6,000 for a ₹2,000 dinner counts ₹2,000. There is no receivable, person,
  group or settlement record: the amount coming back is a plain note.
- **Refunds reduce spending** (`direction=refund` contributes negatively); **income and transfers
  never count** as spending but are recorded so future reconciliation can use them.
- **One-off** is a flag, not a category: trends can separate irregular spends from the regular baseline.
- **Deletion is soft** (`deleted_at`); soft-deleted rows leave every read and can be restored.
- **Amounts are integer minor units (paise)**; dates are the owner's local dates (`core/time.py`,
  ADR-0008). No floating point enters the ledger.
- **`external_ref` is the capture idempotency key**, unique per owner + source when present; manual
  rows leave it NULL.

## Available

One read returns the number **and** the rows that explain it:

```
window            = start (user-local today) → next payday strictly after today
money_on_hand     = Σ bank balances
card_dues         = Σ credit-card balances (outstanding)
bills_due         = Σ one occurrence of each active Bill inside the window (overdue included;
                    a monthly Bill rolls to its next occurrence)
planned_task_costs= Σ Planned cost of open tasks whose scheduled/due date is at or before window end
buffer            = owner setting (default ₹10,000)
available         = money_on_hand − card_dues − bills_due − planned_task_costs − buffer
```

Expected salary and money coming back are never added; a negative number is reported honestly. The
payday day (default 29) and buffer are per-owner settings, never hard-coded in the read. Undated tasks
and resolved tasks never reserve money; a Planned cost outside the window does not count.
`GET /api/finance/overview?as_of=YYYY-MM-DD` accepts a test/preview override for the local day.

**Overdue Bills.** A monthly Bill whose occurrence has already passed is treated as paid for that
cycle: only its *next* occurrence is considered, and if that falls after the window the Bill
contributes nothing. A one-off Bill whose date has passed is still owed, so it is subtracted. v1 has
no per-occurrence "paid" flag, so this is the conservative-for-double-counting rule; mark a Bill
inactive (or delete it) once it is truly gone. The anchor rule for a monthly Bill always reapplies the
stored day-of-month (a 31st Bill is the 28th in February and the 31st again in March — never a drift
chain), and the payday window reapplies the configured payday day the same way after a clamp.

## Task money (finance-owned, detached)

- `finance_task_budgets` holds an optional Planned cost per task, unique per owner + `task_id`.
- `task_id` is a **plain indexed string with no foreign key** on purpose: the tasks domain's 30-day
  purge hard-deletes rows and must not cascade financial history away (ADR-0054). The tasks domain
  gains no money columns.
- Actual cost = the sum of linked Expenses at My share, minus refunds; variance is Actual − Planned.
- Available reads open, dated tasks through `core/cross_domain_reads.open_tasks_dated_through`; a task
  that is done/skipped, soft-deleted, undated or dated beyond the window reserves nothing.
- The task-budget read carries the ledger `currency` on the response and on every linked Expense;
  T4's Tasks money section renders minor units with it.
- `PUT /api/finance/tasks/{task_id}/budget` with `planned_minor: null` clears the plan (the row is
  deleted) while leaving Actual cost intact.

## Assistant surface

All discoverable (none core; ADR-0042/0043/0049), all trust-routed, all writes undoable:

- `finance.summary` (read) — the itemised Available read; emits the `finance.overview` View and, from
  the same ledger read, the `finance.trends` View (#328). Trends rides on the summary so the tool
  catalog stays small (ADR-0042/0043). An explicit `as_of` freezes both the
  Available window and the trends current month. Adds `available_label`, `window_label` and
  `month_spend_label` so the model quotes Indian-grouped prose instead of raw paise.
- `finance.list_transactions` (read) — filtered Expenses/refunds/transfers with `count` (page),
  `total_count` and `total_minor` across the filter, plus a formatted `total_label`.
- `finance.log_expense` (write) — total paid, My share, Head (created inline when new), merchant, date,
  One-off, account and optional task link; re-renders Available; undo soft-deletes the row.
- `finance.update_expense` (write) — correct any of those fields; undo restores the prior values.
- `finance.set_task_cost` (write) — set or clear a task's Planned cost and read Actual/variance; undo
  restores the previous plan.
- Hidden undo adapters: `finance.delete_expense` and `finance.restore_expense` (never on the model's
  tool list).
- **Money units:** every money argument in a Capability schema is documented and accepted **in
  rupees** and converted once through `money.rupees_to_minor` (grouping separators tolerated); storage,
  REST and the ledger are integer paise. Every read the model might quote carries a pre-formatted
  Indian-grouped label, so paise never leak into prose.

## Endpoints (`/api/finance`, JWT, owner-scoped)

- `GET /overview` — Available + components + window + accounts + bills due + planned tasks + month spend.
- `GET|POST /accounts`, `PATCH /accounts/{id}` — bank/credit-card balances; archive rather than delete.
- `GET|POST /heads`, `PATCH /heads/{id}` — list (lazily seeds the eight defaults), rename, reorder,
  archive. Names are unique per owner, case-insensitively.
- `GET /transactions` — filters: `date_from`, `date_to`, `head_id`, `account_id`, `task_id`, `one_off`,
  `direction`, `status` (`posted` / `needs_review`), `q`, `limit`, `offset`. Returns one page of rows
  plus `count` (this page),
  `total_count` (the whole filter) and `total_minor` (net spend across the whole filter at My share) —
  the totals are a separate aggregate query, never a sum of the fetched page.
- `POST|GET|PATCH /transactions/{id}`, `DELETE /transactions/{id}` (soft), `POST .../restore`.
- `GET /trends?months=6` — monthly totals + one-off split, the current month's by-Head split (each
  Head carries its own one-off part, plus a "Not sorted yet" row) and current-month totals. The
  per-Head split keeps the All / Regular / One-off filter consistent across the chart and the list.
- `GET|PUT /settings` — payday day and buffer (defaults 29 and ₹10,000); a GET never creates a row.
- `GET|POST /bills`, `PATCH|DELETE /bills/{id}` — `next_due_on` is derived from the recurrence.
- `GET|PUT /tasks/{task_id}/budget` — Planned, Actual, variance, linked expenses; PUT null clears.
- `GET|POST /mail/connection`, `DELETE /mail/connection`, `GET /mail/connect` — the separate Gmail
  grant (status/reauth/disconnect + consent URL); `GET /auth/google/finance/callback` receives Google's
  redirect and returns to `/money?gmail=...`.
- `GET /review`, `POST /review/{candidate_id}/accept`, `POST /review/{candidate_id}/ignore` — the
  capture review queue; accept optionally overrides the suggested Head.
- `POST /device/ingest` — **device-token auth, not JWT**: a paired Android device uploads one filtered
  batch of notifications or bank SMS (source `phone`/`sms`, ≤25 items, ≤2000 chars each). The device
  row supplies the owner, so a phone cannot choose a user. Reports accepted/duplicates/staged/posted/
  merged/ignored/parse_failed/failed; 202 Accepted.

Every write emits the typed `finance` effect (`EffectResource.finance`); the client maps it to the
whole `["finance"]` query-key family.

## Behaviour and gotchas

- Default Heads (Fuel, Groceries, Dining, Rent, Utilities, Shopping, Subscriptions, Car service) seed
  lazily on the first *write* (`finance.log_expense`/any Expense create) and on a first read. Seeding
  emits no effect token (the triggering read already returns the fresh list).
- Seeded Head ids are **deterministic** (`uuid5` of owner + name) and the seed is an idempotent
  `INSERT ... ON CONFLICT DO NOTHING`, so two concurrent first uses cannot 500 and an id returned by a
  read resolves in a later write even when the read's transaction rolled back.
- Once **any** Head row exists — including an archived one — the defaults are never re-inserted.
  Archiving every Head returns an empty active list; it does not re-seed or violate the unique
  constraint.
- The lazy default-Head seed is written by the read that triggers it: `GET /heads` does not call
  `commit` itself, but the request-scoped session commit persists the flushed seed. That is safe
  because seeding is deterministic (uuid5 ids) and an idempotent upsert keyed by `(user_id, name)`, so
  concurrent first reads converge on one set; once any Head row exists (even archived) the defaults are
  never inserted again. `GET /settings` returns defaults for an owner who has never saved settings
  rather than creating a row (the #297 concurrency lesson). `PUT /settings` creates/updates the row.
- `update_expense` only re-derives My share when the total or the share is in the payload; a
  merchant/Head/date/flag-only correction preserves a split. A lowered total clamps My share to it,
  and undo restores both. The row is refreshed after flush because `updated_at` is a server-side
  onupdate column.
- Every reference and the idempotency key are validated before the row or a Head is mutated, so a
  duplicate `external_ref` cannot leave a partial Head or a half-updated Expense.
- Account and Bill PATCHes reject an explicit `null` for a non-nullable field with a 400 (and a blank
  name), rather than letting a database error escape. A new Head without an explicit `sort_order`
  appends after the owner's last Head.
- Bill amounts and Planned costs are non-negative at both the service seam and the database
  (`CHECK ... >= 0`).
- My share must be between zero and the total; income/transfer rows always use the whole amount.
- Head names are matched case-insensitively; a duplicate is a 400, not a silent second Head.
- Linking an Expense to a task that is not the owner's (or does not exist) is a 400; the task link is
  not required.
- `trends` anchors on the user-local current month; months with no spending still appear (zero), so the
  series cannot silently shift. A refunded One-off subtracts from both totals.
- The tasks purge must never be pointed at finance rows: the detached `task_id` is the contract.
- Capture source records and candidates are never counted in Available or spending; only the canonical
  transaction they materialise is. A capture expense carries `external_ref = Gmail message id`, so a
  replay/duplicate sync merges rather than double-booking.
- Review rows keep raw bodies off the wire: the evidence header (sender, subject, received time) is all
  a reviewer sees, and the encrypted body stays server-side.
- A capture sync commits before its network read and caps messages per pass, so it never holds the
  SQLite writer across I/O and never blocks a request.
- `invalid_grant`/401 flips the connection to `reauth_required`; other failures keep it `active`, keep
  the last watermark and record `last_sync_error` so the next pass self-heals.

## Gmail capture (ADR-0055)

Automated capture is a separate, evidence-first pipeline; manual and Assistant capture remain the
canonical write path. The Gmail connection is a *second* Google grant on the same OAuth client that
Calendar uses — only `gmail.readonly`, its own callback, its own Fernet-encrypted refresh token. It
reads only the label `Jarvis/Finance` (the filter/label contract) and nothing else.

- **Evidence first.** Every matching message becomes an immutable `finance_source_record`: message id,
  sender, subject, received time, parser version and the raw body Fernet-encrypted. Bodies are never
  logged and never enter a prompt; raw evidence is never read by a report.
- **Deterministic parsing.** `capture/parsers.py` is a versioned allowlisted sender+subject registry
  (HDFC/ICICI/SBI/Axis/Kotak formats) with typed extraction of amount, direction, account/card last4,
  merchant, reference and date. No model is involved; a message cannot invent an amount. Sender
  matching is an **exact registered domain** (or a subdomain the bank owns), never a substring, so
  lookalike domains such as `hdfcbank.com.attacker.io` inherit nothing. The amount is anchored to a
  transaction clause: balance/limit clauses ("Avl Bal", "Avl limit") are skipped, so a balance-first
  alert can never auto-post the balance as spending.
- **Classify before counting.** OTP, failed/declined, payment-request and promo messages are evidence
  only. Transfers and card-bill payments never count as spending; refunds subtract; income is not
  spending. EMI conversions and unrecognisable alerts are `unknown` and staged for a human.
- **Match, don't duplicate.** A reference id is the strongest key; then account/card + amount + local
  day + merchant (strong); then the same amount/day with an uncertain merchant (medium → staged).
  Strong matches merge evidence into the existing canonical transaction; the unique
  `(user_id, source, external_ref)` on Expenses plus the source-record identity make a re-sync or
  replay idempotent. A candidate staged as a *possible* duplicate is re-matched when accepted: if a
  strong match exists by then it merges into that row instead of booking a second expense.
- **Trusted parses post; everything else stages.** Auto-book requires an allowlisted template, an
  amount, a direction, a card/account hint and a non-medium dedupe result. Staged candidates appear in
  `GET /api/finance/review` and are accepted (optionally overriding the Head, or setting the
  direction for a staged `unknown`) or ignored; acceptance materialises through the finance service, so
  it is an ordinary audited Expense write. The REST accept itself is not a trust-spine `UndoSpec`
  action: to correct it, edit or delete the expense from the ledger (which the workspace offers with its
  normal undo).
- **Sync.** One scheduler pass every 15 minutes (`finance_gmail_sync`), capped at 20 messages per
  connection. It commits the in-flight read, fetches from Gmail's history cursor (falling back to a
  capped label listing when history has expired), then writes and commits once; a missed pass
  self-heals from the unchanged watermark. A capped history page never advances the watermark past an
  unfetched message (the boundary record is re-read next pass; ingest is idempotent). Each message
  runs in its own savepoint, so one poisoned write cannot strand the rest of the pass. Transient
  failures keep the connection `active` and the old watermark; `invalid_grant`/401 and an
  undecryptable stored token flip it to `reauth_required`. **v1 limitation:** a first/reseed label
  listing whose alert volume exceeds one capped page is re-read page-one until it fits; recorded here
  as a follow-up rather than silently skipping messages.
- **Disconnect** deletes the refresh token, cursor, candidates and raw source records; canonical
  transactions the owner already reviewed stay.

### Manual Google Cloud Console setup (owner, one-time)

1. Enable the Gmail API on the existing project: `gcloud services enable gmail.googleapis.com`.
2. In the OAuth consent screen add the scope `https://www.googleapis.com/auth/gmail.readonly`. The app
   already runs unverified in production for the owner's personal use (<100 users), so the Calendar
   grant is untouched; Google asks for a fresh consent for the finance connection only.
3. Add the redirect URI `<origin>/auth/google/finance/callback` to the existing web OAuth client
   (dev `http://localhost:8000/auth/google/finance/callback`, prod
   `https://jarvis-assist.help/auth/google/finance/callback`). Set
   `GOOGLE_FINANCE_OAUTH_REDIRECT_URI` explicitly, or a Calendar URI ending in
   `/auth/google/callback` derives it; anything else now raises instead of silently sending the
   finance code to the Calendar callback.
4. In Gmail create the label `Jarvis/Finance` and a filter that applies it to bank/card transaction
   alerts, then connect from Money. A missing label surfaces as a quiet `setup_required` state with the
   filter hint; the sync never reads unlabelled mail.

### Evidence lifecycle (follow-up, not yet implemented)

Raw bodies are encrypted evidence and are only deleted by disconnect/reconnect. The intended
lifecycle — a reparse-from-source tool that re-runs improved parsers against retained bodies, plus a
retention purge for evidence-only (never-booked) bodies — is **not implemented yet** and is tracked as
a follow-up; the pipeline retains evidence rather than silently claiming a TTL it does not enforce.

## Android phone capture (ADR-0055, #331)

The Android client's `NotificationListenerService` filters on-device to an allowlist of bank/UPI app
packages and uploads only the notification title/text, package and post time over the existing device
token; an opt-in `READ_SMS` receiver does the same for bank sender IDs in the personal Firebase App
Distribution build. The phone never uploads the notification stream, never backfills, and never sends a
parsed amount the server would trust.

- **Filter on the phone, parse on the server.** `FinanceTransactionFilter` drops non-allowlisted
  packages, OTP/failed/payment-request text, and text with no amount or payment verb. The backend
  re-parses through `parsers.parse_device_capture` (package/sender template → the same typed fields as
  email), so a client bug can cause a miss but never a wrong booking.
- **Same evidence pipeline.** Each accepted item is one immutable `finance_source_record` (source
  `phone` or `sms`, encrypted raw body, parser version) and runs through the shared
  `pipeline._ingest_parsed`: classification, account/card resolution, dedupe and the
  trusted-and-complete auto-book gate. Phone notifications usually lack account/card identity, so most
  land in the review queue; a complete bank SMS can auto-post. Transfers/card payments, refunds, OTPs,
  failures, payment requests, promos and EMI conversions are never booked as spending.
- **Idempotency and caps.** The client derives `external_id` from source/sender/post time/text, and the
  source-record unique key `(user_id, source, external_message_id)` makes a retry a counted duplicate
  rather than a second booking. Batches are capped at 25 items server-side (20 client-side); each item
  is independent, so one bad item cannot strand its batch.
- **Owner scope.** `POST /api/finance/device/ingest` authenticates with the wellbeing device token
  (`get_device_from_token`), resolves the owner from the device row, and never accepts a user id from
  the request body.
- **Client contract.** `mobile/android-wellbeing-app/src/test/resources/finance_device_capture_contract.json`
  is read by both the Kotlin filter test and `test_finance_capture_device.py`, so a drift in an
  allowlist or amount extraction fails a suite.
- **What is not covered.** No notification backfill or history; force-stop and OEM battery savers can
  leave gaps; SMS capture is unavailable in a Play build (Play's SMS policy needs default-handler
  status or the money-management exception, plus a declaration). Setup steps and the Play-build
  removal checklist live in `mobile/README.md`.

## Frontend

The Money workspace (`/money`) with `finance.overview`/`finance.trends` web components, the review
strip and the task Planned/Actual section are live (#327/#328/#329). The spending-trends chart and
by-Head renderers under `frontend/src/components/charts/` are shared by the page and the Pane; the
one-off split is data from this read, not a second query. The effect token and query-key family live
in `frontend/src/lib/effects.ts` and `lib/queryKeys.ts`.

## Tests

- `backend/tests/domains/test_finance_windows.py` — payday/months/Bill-occurrence arithmetic.
- `backend/tests/domains/test_finance_service.py` — ledger semantics, Available components, trends,
  soft delete/restore, Heads, task budgets, the detached task id and the finance effect.
- `backend/tests/test_capabilities_finance.py` — registry/scopes, the itemised View, log/update/set-cost
  undo round-trips, filters and validation through the trust-routed capability seam.
- `backend/tests/domains/test_finance_router.py` — REST owner scoping, effects headers, status codes,
  settings/bills/task-budget surfaces and the `as_of` override.
- `backend/tests/domains/test_finance_migration.py` — up/down on a scratch DB, partial unique index and
  the no-FK task reference.
- `backend/tests/domains/test_finance_capture_device.py` — device-token ingest auth/owner scope/caps,
  the shared Kotlin↔backend contract fixture, idempotent retries, encrypted evidence, staging and the
  never-book-as-spending classifications.
- `backend/tests/domains/test_finance_capture_parsers.py` — pinned sender/template fixtures, adversarial
  messages (OTP/failed/request/promo/EMI/missing amount/injection), deterministic Head suggestions.
- `backend/tests/domains/test_finance_capture_pipeline.py` — auto-post/stage, evidence encryption,
  idempotent replay, strong/medium dedupe, reference-id matching, review accept/ignore and the rule
  that transfers/income/refunds never count as spending.
- `backend/tests/domains/test_finance_capture_oauth.py` — crypto round-trip, OAuth state, separate
  connect/reconnect, reauth and label-missing lifecycles, disconnect purge vs kept ledger.
- `backend/tests/domains/test_finance_capture_sync.py` — watermark advance/idempotency, failure keeps
  the cursor, disconnected no-op and the scheduler job's failure isolation.
- `backend/tests/domains/test_finance_capture_router.py` — review accept/ignore, owner scoping, the mail
  connection surface and the callback redirects.
- `backend/tests/domains/test_finance_capture_migration.py` — capture tables, evidence cascade and
  rollback on a scratch DB.
