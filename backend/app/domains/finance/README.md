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
- `capture/` — the evidence-first, source-agnostic capture core (ADR-0055): `models.py` (import cursor,
  immutable source record, review candidate), `crypto.py` (Fernet/HKDF for raw bodies),
  `candidate.py` (the typed `ParsedCandidate`, deterministic Head suggestion, merchant key),
  `pipeline.py` (store → match → auto-post/stage via `ingest_parsed`; review accept/ignore),
  `service.py` (review read surface) and `router.py` (review + Gmail routes). Gmail (#353) adds
  `gmail_client.py` (the one Google boundary), `gmail_query.py` (the composed search and sender
  allowlist), `gmail_service.py` (connection lifecycle + bounded sync) and `evidence.py` (one message =
  one immutable source record). Phone and SMS capture were removed (#351); email is the only source.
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
  400, not a 500. The key is normalised exactly once, on the way in. The email pipeline (#354) is
  the ingest consumer: it calls `find_payee_rule` (Head, type, tags, title) before any AI guess.
  **Rules are forward-looking**: deleting or editing one never touches past rows.
- **Always for this payee** (#357): `POST /transactions/{id}/rule` with optional body
  `{fields: ["head_id","direction","tags","title"]}` — the fields the owner actually corrected (the
  Money screen sends the changed subset; omitted means Head, type and tags, and the title is only
  learned when listed). It keys the row's counterparty (fallback merchant) through
  `payee_match_key` (400 if nothing identifying, or nothing to teach), creates or updates the owner's
  rule from the row's *current* values for those fields (an empty value never wipes what the rule
  knows), then re-applies the rule, all time, to the owner's other live rows of the same key that
  are not `user_edited`, without claiming them. A row's type is never moved across the
  inflow/outflow boundary (refund/income vs expense/investment/transfer; head and tags still apply),
  My share follows a type that is not expense/refund, and status is never changed: a row that was
  asking a question keeps asking, now with the fields filled in. Returns
  `{rule, applied_count, undo_token}`. The token is a `finance_rule_undos` row holding, per changed
  row and for the rule, the before and applied values; `POST /rules/undo/{token}` (204) reverts each
  field only while it still holds the applied value (so later edits or a newer application stay),
  deletes a rule the action created only if it is unchanged, skips rows the owner has edited since,
  never resurrects a deleted rule, expires after 24 hours, and is a 404 when unknown, used, expired
  or another owner's. Both writes emit the finance effect.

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
- `POST /transactions/{id}/rule`, `POST /rules/undo/{token}` — see "Always for this payee".
- `GET /trends?months=6` — monthly totals + one-off split, the current month's by-Head split (each
  Head carries its own one-off part, plus a "Not sorted yet" row) and current-month totals. The
  per-Head split keeps the All / Regular / One-off filter consistent across the chart and the list.
- `GET|PUT /settings` — payday day and buffer (defaults 29 and ₹10,000); a GET never creates a row.
- `GET|POST /bills`, `PATCH|DELETE /bills/{id}` — `next_due_on` is derived from the recurrence.
- `GET|PUT /tasks/{task_id}/budget` — Planned, Actual, variance, linked expenses; PUT null clears.
- `GET /review`, `POST /review/{candidate_id}/accept`, `POST /review/{candidate_id}/ignore` — the
  capture review queue; accept optionally overrides the suggested Head.
- `GET /gmail/connection`, `GET /gmail/connect`, `DELETE /gmail/connection` — the
  Gmail connection (below). The OAuth callback is `GET /auth/google/finance/callback` (no `/api`).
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
  transaction they materialise is. A capture expense carries `external_ref` equal to the source message
  id, so a retried ingest merges rather than double-booking.
- Review rows keep raw bodies off the wire: the evidence header (sender, subject, received time) is all
  a reviewer sees, and the encrypted body stays server-side.

## Gmail capture (ADR-0055, #353)

Money reads the owner's Gmail as **evidence only**: this ticket stores mail; it
never books, stages or parses anything from email (the LLM extraction pipeline,
#354, consumes the stored evidence). Manual and Assistant capture remain the
canonical write path, and the server never books from untrusted text.

- **Separate connection.** A finance Google grant on the existing OAuth client requesting only
  `gmail.readonly`, with its own redirect (`GOOGLE_FINANCE_OAUTH_REDIRECT_URI`, derived from the
  Calendar redirect by swapping the path to `/auth/google/finance/callback` when unset), a signed
  state JWT (with an `aud` so it is not a bearer token, and a nonce bound to an HttpOnly cookie), and a Fernet-encrypted refresh token (`finance_gmail_connections`, one row per owner).
  Calendar's connection is never touched. `invalid_grant` / a 401 / an undecryptable token flips the
  row to `reauth_required` (the UI banner); a reconnect swaps the credential in place and keeps the
  sync position. **Disconnect deletes the credential row; stored evidence stays** (wipe it separately).
  The callback 302s to `/money?gmail=connected` or `/money?gmail=error` on the SPA origin and never
  honours a `next` parameter.
- **No label contract.** Jarvis composes the search (`gmail_query.build_query`):
  `after:YYYY/MM/DD (from:(<sender allowlist>) OR (<finance keywords>))`. The allowlist is one grouped
  constant (`SENDER_ALLOWLIST`: banks/cards, merchants, investments); keywords are `FINANCE_KEYWORDS`
  (debited, credited, "transaction alert", spent, "payment received", receipt, invoice,
  "order confirmed", SIP, "consolidated account statement"). The allowlist only decides what is
  *read*; trust comes from the DKIM domain stored on the evidence, never from the From header.
- **Six-month backfill, then incremental.** The first connect starts a backfill (window = 183 days):
  pages of `messages.list` over the query, newest first, **at most 200 messages listed per pass**; the
  page token is persisted on the connection (`backfill_page_token`, `backfill_imported`,
  `backfill_window_start`) and the history id is seeded on the first pass. When the listing is
  exhausted the state becomes `done` and later passes read `users.history.list` from `history_id`,
  keeping only added messages that match the same query. The query window starts at
  `history_synced_at` (when the watermark was last known complete; advanced only when a history read
  drains uncapped), so a backlog or reauth gap loses nothing. A 404 (expired history) re-scans the
  query from `rescan_from` through the same bounded backfill machinery. Connecting a different
  mailbox resets the position and restarts the backfill.
- **Scheduler.** `finance_gmail_sync` runs every 10 minutes (`*/10 * * * *`, `max_instances=1`) over
  every `active` connection; one user per session and commit, a user's failure is logged and
  swallowed, and the Google read runs in a thread **after the read transaction is committed**, so no
  network call is ever inside a write transaction. A successful connect kicks one pass immediately
  (no parallel "sync now" control); concurrent passes for one owner are skipped. A message Gmail will
  not return is retried for 3 passes (cursors held), then recorded as a `failed` evidence stub.
- **Evidence.** Each message becomes ONE immutable `finance_source_record` (`source = gmail`, the
  Gmail message id as the idempotency key): From, the **DKIM-authenticated signing domain** parsed from
  Gmail's own `Authentication-Results` (only the topmost header, only `mx.google.com`, comments/quotes stripped, From-aligned pass preferred; null when absent, failed
  or from a foreign authserv-id), subject, received time, the text body (HTML stripped, whitespace
  collapsed, capped at 32k characters) Fernet-encrypted, and PDF attachment metadata
  (`attachments_json`: attachment id, filename, size, mime; bytes are fetched on demand later for
  CAS). `parse_state` starts `pending` and moves to `extracted` / `ignored` / `failed` in #354.
  Bodies are never logged.

### Shared pipeline (source-agnostic)

The pieces below predate Gmail capture and are unchanged; #354 decides how email feeds them.

- **Typed candidates, verified in code.** A source adapter hands the pipeline a
  `ParsedCandidate` (amount, direction, account/card last4, merchant, reference,
  date). A message cannot invent an amount; how email extraction is verified is
  decided in #354.
- **Classify before counting.** OTP, failed/declined, payment-request and promo
  messages are evidence only. Transfers
  and card-bill payments never count as spending; refunds subtract; income is not
  spending. EMI conversions and unrecognisable alerts are `unknown` and staged
  for a human.
- **Match, don't duplicate.** A reference id is the strongest key; then
  account/card + amount + local day + merchant (strong); then the same amount/day
  with an uncertain merchant (medium → staged). Strong matches merge evidence into
  the existing canonical transaction; the unique `(user_id, source, external_ref)`
  on Expenses plus the source-record identity make a retried ingest idempotent. A
  candidate staged as a *possible* duplicate is re-matched when accepted: if a
  strong match exists by then it merges into that row instead of booking a second
  expense.
- **Trusted parses post; everything else stages.** Auto-book requires a
  trusted source, an amount, a direction, a card/account hint and a
  non-medium dedupe result. Staged candidates appear in `GET /api/finance/review`
  and are accepted (optionally overriding the Head, or setting the direction for
  a staged `unknown`) or ignored; acceptance materialises through the finance
  service, so it is an ordinary audited Expense write. The REST accept itself is
  not a trust-spine `UndoSpec` action: to correct it, edit or delete the expense
  from the ledger (which the workspace offers with its normal undo).
- **Imported history.** `ingest_parsed(imported_history=True)` marks a history import but is **not
  a weaker gate**: an imported item auto-books exactly when a live one would; only lower-confidence
  items stage, with an "Imported from your message history" note.

### Evidence lifecycle (follow-up, not yet implemented)

Raw bodies are encrypted evidence and are retained until the capture state is
deleted. The intended lifecycle — a reparse-from-source tool that re-runs
improved extraction against retained bodies, plus a retention purge/tombstone policy
for evidence-only (never-booked) bodies — is **not implemented yet** and is
tracked as a follow-up; the pipeline retains evidence rather than silently
claiming a TTL it does not enforce.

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
- `backend/tests/domains/test_finance_capture_candidate.py` — deterministic Head suggestion and the
  merchant matching key.
- `backend/tests/domains/test_finance_capture_pipeline.py` — driven by hand-built `gmail` candidates
  (`finance_capture_fixtures.py`): auto-post/stage, evidence encryption,
  idempotent replay, strong/medium dedupe, reference-id strong merge (same reference id, different amount/merchant/day),
  review accept/ignore, and the spending reads for non-expense kinds (transfer and income contribute 0,
  a refund subtracts).
- `backend/tests/domains/test_finance_capture_router.py` — review accept/ignore and owner scoping.
- `backend/tests/domains/test_finance_capture_migration.py` — capture tables, evidence cascade, the
  Gmail connection/evidence-column migration and rollback on a scratch DB.
- `backend/tests/domains/test_finance_gmail_query.py` — the composed search shape and bounds.
- `backend/tests/domains/test_finance_gmail_client.py` — DKIM parsing, HTML/PDF normalization and the
  bounded backfill/incremental reads over a fake Gmail service.
- `backend/tests/domains/test_finance_gmail_oauth.py` — connect/reconnect/disconnect/reauth, REST and
  the callback redirect contract, with Google stubbed.
- `backend/tests/domains/test_finance_gmail_sync.py` — evidence-only sync, idempotency, backfill
  resume and handover, history-expiry fallback, no network in a write transaction, the scheduler job.
