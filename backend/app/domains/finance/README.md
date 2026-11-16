# Finance domain

Money is the owner's personal ledger and the one trustworthy answer to "how much can I spend before
payday?". This README is the living record of what the domain does; update it when behaviour changes.
The architecture and capture decisions are [ADR-0054](../../../../docs/adr/0054-finance-is-a-jarvis-domain.md)
and [ADR-0055](../../../../docs/adr/0055-money-capture-is-evidence-first-and-human-reviewed.md).

## Files

- `models.py` — `FinanceAccount` (bank money on hand, credit-card dues or an investment platform),
  `FinanceHead` (an owner-defined spending Head), `FinanceTransaction` (the Expense primitive and the
  only ledger row), `FinanceTaskBudget` (the optional Planned cost of a task), `FinanceBill` (a known
  upcoming charge), `FinanceSettings` (payday day + buffer) and `FinancePayeeRule` (what the owner
  taught Jarvis about one payee). Constants for the allowed vocabularies, the spending directions, the
  tag limits and the fifteen default Heads live here too.
- `normalize.py` — pure text normalisers: `payee_match_key` (the **one** payee-rule key; the email
  pipeline and "always for this payee" reuse it), `normalize_tags` and `normalize_place`.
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
- `capture/` — the evidence-first phone capture pipeline (ADR-0055, v1 phone-only): `models.py`
  (import cursor, immutable source record, review candidate), `crypto.py` (Fernet/HKDF for raw
  bodies), `parsers.py` (versioned allowlisted Android notification/SMS registry, classification,
  deterministic Head suggestion), `pipeline.py` (store → parse → match → auto-post/stage; review
  accept/ignore), `service.py` (device batch ingest, review read surface) and `router.py`
  (`/api/finance/device/ingest`, `/api/finance/review`). No email/Gmail code path exists in v1.
- Capabilities live beside the other Assistant surfaces in `backend/app/ai/capabilities/finance.py`;
  View Component specs for `finance.overview` and `finance.trends` are in
  `backend/app/ai/capabilities/views.py`.

## The ledger contract

- **An Expense stores the total paid and My share.** `amount_minor` is the whole bill;
  `my_share_minor` is the owner's part and defaults to it. Spending, trends and Actual cost aggregate
  **My share only** — paying ₹6,000 for a ₹2,000 dinner counts ₹2,000. There is no receivable, person,
  group or settlement record: the amount coming back is a plain note.
- **A row has one type** (`direction`): `expense`, `refund`, `income`, `transfer` (Moved between
  yours) or `investment`. **Only expenses and refunds are spending** — refunds subtract; income,
  transfers and investments never count in spending, trends, month spend or a task's Actual cost, and
  are never split (My share is the whole amount). Each has its own month figure instead.
- **An unanswered row counts nowhere.** A `needs_review` row's type is still a guess, so it is left
  out of Spent, Invested, Came in, Moved, trends and the overview's month spend until the owner
  answers; the month reports it as `needs_review_count` / `needs_review_minor` ("waiting on you").
  The list's `total_minor` leaves them out too unless the filter asks for them (`needs_review=true` /
  `status=needs_review`), so the list, the month and `finance.summary` agree; `total_count` still
  counts every matching row. A task's Actual cost still counts linked rows.
- **One-off** is a flag, not a category: trends can separate irregular spends from the regular baseline.
- **Titles, tags, places.** `title` is the human line the feed shows (the UI falls back to `merchant`).
  `tags` is a JSON list normalised to lower-kebab, de-duplicated, at most 8 tags of at most 40 chars;
  normalisation is Unicode-aware (letters, digits and combining marks in any script survive, so
  `café-run` and Telugu/Hindi tags keep their script) and trims rather than rejects, the same way for
  the owner, the Assistant and capture. A trip is just a tag (`vizag-trip`), not a separate record.
  `place` is a normalised city/locality, set by capture or REST (the Assistant's write tools do not
  take it, ADR-0042 addendum #11).
- **`counterparty`** is the payee/payer (for an investment, the platform). **`counter_account_id`** is
  the other own account of a transfer; it must be the owner's and differ from `account_id`.
- **Inline review.** A `needs_review` row may carry `review_question` and up to three
  `review_options` (`{label, patch}`). A one-tap answer may only reclassify the row: a patch may carry
  `direction`, `head_id`, `head`, `title`, `tags`, `counterparty`, `counter_account_id`, `place` and
  `one_off` — never money, the date, the account, the source identity, a task link, a note, the
  merchant or review state. It is validated as a `TransactionUpdate`, every reference must already
  be the owner's, and a Head named by `head` must already exist (a tap never creates a Head). It is
  stored with only the keys it sets. Answering is a PATCH with that patch plus `status: "posted"`. Posting
  **keeps** the question and options stored (the UI shows them only while the row needs review), and
  PATCH accepts `review_question`/`review_options`, so undoing an answer re-sends the prior status,
  fields and review state and restores the row exactly.
- **`user_edited`** is set when an owner edit (REST PATCH or `finance.update_expense`) actually
  **changes** the title, Head, tags, type, total or My share. Re-sending a current value (answering
  with the type the row already has), accepting a guess, review state, a note, a place, a
  counterparty or a task link never claims the row; an undo that restores those fields may leave it
  `user_edited`. Automated passes (receipt enrichment, rule re-apply, re-import) must never
  overwrite a `user_edited` row; automated callers pass `owner_edit=False` to `update_transaction`. A manual
  (`source=manual`) row is owner-authored by construction, so automated passes skip it too.
- **Deletion is soft** (`deleted_at`); soft-deleted rows leave every read and can be restored.
- **Amounts are integer minor units (paise)**; dates are the owner's local dates (`core/time.py`,
  ADR-0008). No floating point enters the ledger.
- **`external_ref` is the capture idempotency key**, unique per owner + source when present; manual
  rows leave it NULL.
- **Evidence.** A row's evidence is the source records linked to it by a capture candidate
  (`candidate.transaction_id`, booked or merged) or named by its `external_ref` on the same source;
  `evidence_count` on every row is that set's size. Only headers reach the wire, never bodies.
- **Accounts** may be `bank`, `credit_card` or `investment` (a platform; never part of Available).
  `discovered` marks an account Jarvis created from evidence; any owner PATCH other than archiving
  (or `{discovered: false}`) confirms it — archiving a discovered account is not a confirmation.
  `balance_as_of` is when the balance was last stated: creating an account with a balance, or an
  owner PATCH of the balance, stamps now unless the caller says otherwise.
- **Payee rules** (`finance_payee_rules`) map a normalised payee key to an optional Head, type, tags
  and title. `match_key` is always stored through `normalize.payee_match_key` and is unique per
  owner, so "RAZ*Swiggy Bangalore" and "swiggy@okhdfc" are the same rule (`swiggy`). A lone VPA keys
  on its whole local part, digits included (`paytm.d92533186@pty` → `paytm d92533186`), so QR
  merchants on one aggregator never share a rule; a name drops gateway/rail prefixes (`RAZ*`, `RSP*`,
  `UPI/`), handles, digit noise, trailing legal forms (including truncations such as `PRIV`,
  `PVT LT`, `PTE`; ordinary words like "Company" stay) and a trailing city/country. A string that
  is only noise (a bare or phone-number VPA, a handle, a city, an aggregator stub like "Paytm" or
  "PhonePe QR", fewer than three characters) has no key and is rejected. A racing duplicate is a
  400, not a 500. Applying rules on
  ingest and re-applying them to past rows are T4/T7; this domain owns the table, the key and CRUD.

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
  `month_spend_label` so the model quotes Indian-grouped prose instead of raw paise. It also carries
  the month cash flow (`cash_flow`, the same read as `GET /month`) with `invested_label`,
  `income_label` and `moved_label` (Spent is quoted once, as `month_spend_label`), so "how much did I
  invest" and "how much did I spend" come from the same ledger as the screen. Available never adds
  expected salary; the cash flow's income is money already received.
- `finance.list_transactions` (read) — filtered rows (by date, Head, `tag`, type incl. `investment`,
  account, one-off, text over title/merchant/counterparty/note) with `count` (page), `total_count`
  and `total_minor` across the filter, plus a formatted `total_label`. Rows carry `title`, `tags`,
  `place` and `counterparty` for the model to quote.
- `finance.log_expense` (write) — total paid, My share, Head (created inline when new), merchant,
  `title`, `tags`, the type (`direction`, default `expense`; `investment` books Invested with
  the merchant as the platform), date, One-off, account and optional task link; re-renders Available;
  undo soft-deletes the row.
- `finance.update_expense` (write) — correct any of those fields (a changed title/Head/tags/type/
  amount marks the row `user_edited`);
  undo restores the prior values, including My share when the type changed.
- Payee rules have no Assistant tool by design: they are taught from a correction ("always for this
  payee", #357), not a second write the model chooses.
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
- `GET|POST /accounts`, `PATCH /accounts/{id}` — bank/credit-card/investment balances with
  `discovered` and `balance_as_of`; any PATCH confirms a discovered account; archive rather than delete.
- `GET|POST /heads`, `PATCH /heads/{id}` — list (lazily seeds the fifteen defaults), rename, reorder,
  archive. Names are unique per owner, case-insensitively.
- `GET /transactions` — filters: `date_from`, `date_to`, `month=YYYY-MM` (sugar for the two; an explicit
  bound wins), `head_id` (`none` = rows with no Head, the "Not sorted yet" bar), `account_id`,
  `task_id`, `one_off`, `direction` (one type or a comma-separated list, e.g. `expense,refund`; an
  unknown type is a 400), `status` (`posted` / `needs_review`), `needs_review=true` (alias of
  `status=needs_review`), `tag` (exact, normalised), `q` (title/merchant/counterparty/note), `limit`,
  `offset`. Ordered `occurred_on DESC, created_at DESC`, then insertion order newest first (SQLite
  `rowid`), so rows booked in the same second keep a stable order. Returns one page of rows plus
  `count` (this page), `total_count` (the whole filter) and `total_minor` (net spend across the whole
  filter at My share) — the totals are a separate aggregate query, never a sum of the fetched page.
- `POST|GET|PATCH /transactions/{id}`, `DELETE /transactions/{id}` (soft), `POST .../restore`. Rows
  carry `title`, `tags`, `counterparty`, `counter_account_id`, `place`, `review_question`,
  `review_options`, `user_edited` and `evidence_count`; POST/PATCH accept the editable ones.
- `GET /transactions/{id}/evidence` — the source records behind a row:
  `{id, source, kind, sender, subject, received_at, summary}`, never the raw body. `kind` is
  `bank_alert`/`card_alert`/`investment` from the candidate's account, else `other`, until the email
  pipeline stores an extraction kind (`merchant_receipt`/`statement`); `summary` is the parse note.
- `GET /month?month=YYYY-MM` (default: owner-local current month) — Spent (expense My share − refunds),
  Invested, Came in (income), Moved (transfers) — all posted rows only — the month's
  `needs_review_count` and `needs_review_minor` (total amount waiting on the owner), spending `by_head`
  (with "Not sorted yet"), `invested_by_platform` (counterparty → merchant → account name, grouped
  on the payee key so "Zerodha Broking" and "ZERODHA BROKING LTD" are one platform shown under its
  most common spelling) and the top ten spending `top_tags` with their first/last day.
  **`moved_minor` sums transfer rows as they are**: a self-transfer seen from both sides must be one
  row (debit side, with `counter_account_id`) or it is counted twice — the transfer-pairing pass (T5)
  merges both legs into one row rather than booking two.
- `GET|POST /rules`, `PATCH|DELETE /rules/{id}` — payee rules
  `{id, match_key, label, head_id, direction, tags, title, created_at, updated_at}`; `match_key` is
  normalised on write and unique per owner (a duplicate, or a key with nothing identifying left, is a
  400); `label` defaults to the raw string given.
- `GET /trends?months=6` — monthly totals + one-off split, the current month's by-Head split (each
  Head carries its own one-off part, plus a "Not sorted yet" row) and current-month totals. The
  per-Head split keeps the All / Regular / One-off filter consistent across the chart and the list.
- `GET|PUT /settings` — payday day and buffer (defaults 29 and ₹10,000); a GET never creates a row.
- `GET|POST /bills`, `PATCH|DELETE /bills/{id}` — `next_due_on` is derived from the recurrence.
- `GET|PUT /tasks/{task_id}/budget` — Planned, Actual, variance, linked expenses; PUT null clears.
- `GET /review`, `POST /review/{candidate_id}/accept`, `POST /review/{candidate_id}/ignore` — the
  capture review queue; accept optionally overrides the suggested Head.
- `POST /device/ingest` — **device-token auth, not JWT**: a paired Android device uploads one filtered
  batch of notifications or bank SMS (source `phone`/`sms`, ≤25 items, ≤2000 chars each). The device
  row supplies the owner, so a phone cannot choose a user. Reports accepted/duplicates/staged/posted/
  merged/ignored/parse_failed/failed; 202 Accepted.

Every write emits the typed `finance` effect (`EffectResource.finance`); the client maps it to the
whole `["finance"]` query-key family.

## Behaviour and gotchas

- Default Heads (Fuel, Groceries, Dining, Travel, Shopping, Bills, Rent, Subscriptions, Car, Health,
  Entertainment, Home, Gifts, Education, Personal care) seed lazily on the first *write*
  (`finance.log_expense`/any Expense create) and on a first read. Seeding emits no effect token (the
  triggering read already returns the fresh list). An owner seeded with the earlier eight keeps them:
  the seed never runs again once any Head exists.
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
  transaction they materialise is. A capture expense carries `external_ref` equal to the phone-derived
  message id, so a retried upload merges rather than double-booking.
- Review rows keep raw bodies off the wire: the evidence header (sender, subject, received time) is all
  a reviewer sees, and the encrypted body stays server-side.
- Device ingest is capped at 25 items per batch and commits once per batch; the phone derives the
  external id from message content so a retry is idempotent and never double-books.

## Phone capture (ADR-0055, v1 phone-only)

Automated capture is an evidence-first pipeline fed by the paired Android device;
manual and Assistant capture remain the canonical write path. **v1 does not read
email**: Gmail/email reading is deferred, not designed away. The phone's
notification listener (allowlisted bank/UPI apps, personal build) and opt-in SMS
forward filtered bank alerts; the server re-parses deterministically and never
books from untrusted text.

- **Evidence first.** Every eligible message becomes an immutable
  `finance_source_record`: source (`phone`/`sms`), message id, sender, subject,
  received time, parser version and the raw body Fernet-encrypted. Bodies are
  never logged and never enter a prompt; raw evidence is never read by a report.
- **Deterministic parsing.** `capture/parsers.py` is a versioned allowlisted
  Android package / bank-SMS-sender registry with typed extraction of amount,
  direction, account/card last4, merchant, reference and date. No model is
  involved; a message cannot invent an amount. The amount is anchored to a
  transaction context: balance/limit phrases ("Avl Bal", "Avl limit") are
  skipped, so a balance-first alert can never auto-post the balance as spending.
- **Classify before counting.** OTP, failed/declined, payment-request and promo
  messages are evidence only (and the phone drops most before upload). Transfers
  and card-bill payments never count as spending; refunds subtract; income is not
  spending. EMI conversions and unrecognisable alerts are `unknown` and staged
  for a human.
- **Match, don't duplicate.** A reference id is the strongest key; then
  account/card + amount + local day + merchant (strong); then the same amount/day
  with an uncertain merchant (medium → staged). Strong matches merge evidence into
  the existing canonical transaction; the unique `(user_id, source, external_ref)`
  on Expenses plus the source-record identity make a retried upload idempotent. A
  candidate staged as a *possible* duplicate is re-matched when accepted: if a
  strong match exists by then it merges into that row instead of booking a second
  expense.
- **Trusted parses post; everything else stages.** Auto-book requires an
  allowlisted template, an amount, a direction, a card/account hint and a
  non-medium dedupe result. Staged candidates appear in `GET /api/finance/review`
  and are accepted (optionally overriding the Head, or setting the direction for
  a staged `unknown`) or ignored; acceptance materialises through the finance
  service, so it is an ordinary audited Expense write. The REST accept itself is
  not a trust-spine `UndoSpec` action: to correct it, edit or delete the expense
  from the ledger (which the workspace offers with its normal undo).
- **Upload path.** `POST /api/finance/device/ingest` takes a paired-device batch
  (source `phone`/`sms`, ≤25 items, ≤2000 chars each), deduplicates per external
  id and reports accepted/duplicates/staged/posted/merged/ignored/parse_failed/
  failed. The import cursor tracks the last successful batch per source.
- **One-time SMS history import (backfill).** The phone may import existing bank
  SMS once. `stage_only: true` marks the import but is **not a weaker gate**: an
  imported item auto-books exactly when a live capture would (trusted parser +
  amount + account/card identity + non-medium dedupe), so a clear historical
  spend lands in the ledger directly; only lower-confidence items stage, with an
  "Imported from your message history" note. The marker is not persisted on
  booked rows — a booked import is an ordinary `source=sms` transaction. A strong match still
  merges (never a duplicate) and re-imports are idempotent per external id. On
  the real inbox this books the large majority and leaves only the ambiguous
  rows (truncated "Sent Rs…" alerts, missing account identity) for review.

### Evidence lifecycle (follow-up, not yet implemented)

Raw bodies are encrypted evidence and are retained until the capture state is
deleted. The intended lifecycle — a reparse-from-source tool that re-runs
improved parsers against retained bodies, plus a retention purge/tombstone policy
for evidence-only (never-booked) bodies — is **not implemented yet** and is
tracked as a follow-up; the pipeline retains evidence rather than silently
claiming a TTL it does not enforce.

## Android phone capture (ADR-0055, #331)

The Android client's `NotificationListenerService` filters on-device to an allowlist of bank/UPI app
packages and uploads only the notification title/text, package and post time over the existing device
token; an opt-in `READ_SMS` receiver does the same for bank sender IDs in the personal Firebase App
Distribution build. The phone never uploads the notification stream and never sends a parsed amount the
server would trust; a bounded one-time SMS import is the only history path.

- **Filter on the phone, parse on the server.** `FinanceTransactionFilter` drops non-allowlisted
  packages, OTP/failed/payment-request text, and text with no amount or payment verb. The backend
  re-parses through `parsers.parse_device_capture` (package/sender template → the same typed fields as
  alert), so a client bug can cause a miss but never a wrong booking.
- **Bank SMS are matched by their DLT header.** A real sender id is
  `<two-letter operator>-<six-char header>-<type>` (`AD-HDFCBK-S`, `JX-ICICIT-S`, `VA-DOPBNK-G`).
  Operator codes change by circle and the type letter is T/S/P/G, so both sides reduce the id to the
  six-char header before the allowlist (`parsers._BANK_SMS_SENDERS`, mirrored by
  `FinanceCaptureConfig.BANK_SMS_SENDERS`). Enumerating operator prefixes instead silently dropped
  every real bank SMS (#344). A non-DLT id (phone number, short code) is never allowlisted.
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
- `backend/tests/domains/test_finance_ledger_v2_router.py` — the richer-ledger REST contract (#352):
  titles/tags/places/review options, `user_edited`, tag/no-Head/type-list/needs-review/month filters,
  same-second ordering, the month cash flow (Spent excludes transfer/investment/income, refunds
  subtract), evidence headers and owner scoping, investment and discovered accounts, payee-rule CRUD
  and the fifteen default Heads.
- `backend/tests/domains/test_finance_ledger_v2_migration.py` — the richer-ledger migration up/down on
  a scratch DB with an old-shape row, the widened CHECKs, the partial index staying partial and the
  downgrade's vocabulary mapping.
- `backend/tests/domains/test_finance_normalize.py` — payee match keys (gateway/rail prefixes, UPI
  handles, digit noise, corporate suffixes, trailing city/country), tag and place normalisation.
- `backend/tests/domains/test_finance_capture_device.py` — device-token ingest auth/owner scope/caps,
  the shared Kotlin↔backend contract fixture, idempotent retries, encrypted evidence, staging and the
  never-book-as-spending classifications.
- `backend/tests/domains/test_finance_capture_parsers.py` — pinned Android notification/SMS parser
  templates, adversarial messages (OTP/failed/request/promo/missing amount), amount anchoring and
  deterministic Head suggestions.
- `backend/tests/domains/test_finance_capture_pipeline.py` — auto-post/stage, evidence encryption,
  idempotent replay, strong/medium dedupe, reference-id matching, review accept/ignore and the rule
  that transfers/income/refunds never count as spending.
- `backend/tests/domains/test_finance_capture_router.py` — review accept/ignore, owner scoping and the
  device-token ingest surface.
- `backend/tests/domains/test_finance_capture_migration.py` — capture tables, evidence cascade and
  rollback on a scratch DB.
