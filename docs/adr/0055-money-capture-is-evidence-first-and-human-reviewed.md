# Money capture is evidence-first and human-reviewed

## Context

Money's core ledger ships with manual and Assistant capture first: a typed write from the Conversation
or the Money page creates an Expense directly, and undo covers it. Automated capture is later tracer
work under [ADR-0054](0054-finance-is-a-jarvis-domain.md) — Gmail transaction-alert emails and
Android phone messages (UPI/bank app notifications and bank SMS). It is net-new: the repo has no
Gmail read integration and the Android app has no notification-listener service or SMS permission.

The data is messy in a specific, known way. One real payment routinely arrives two or three times — a
bank SMS, a card email, a UPI app notification, later a statement line — while the same channels also
carry OTPs, promos, payment requests, failed or declined attempts, reversals, EMI conversions, transfers
between the owner's own accounts, and credit-card bill payments. Treating every parsed message as
spending would inflate the totals; treating none as reliable would miss most of the month.

The channel is also attacker-controlled: anyone can email the owner, so transaction email text is an
indirect prompt-injection channel. Gmail's read scope is restricted (Calendar's is only sensitive). The
existing Google OAuth app is published unverified, in production, for a personal-use (fewer than 100
users) audience; Google issues seven-day refresh tokens to "Testing"-status apps, so production status
matters. On Android, SMS read on Google Play requires the app to be the default SMS handler or to win
the discretionary "SMS-based money management" exception; Jarvis currently ships over Firebase App
Distribution, and notification access is a user-granted special access with no backfill.

Raw bank alerts are the most sensitive data Jarvis would store: balances, account and card digits,
salary and merchants.

## Decision

**Capture is one evidence-first pipeline owned by finance, with a human gate for anything that is not
certain.**

**Scope.** Manual and Assistant capture write canonical Expenses directly and are undoable; the pipeline
below is for automated sources and arrives with the capture tickets.

**Evidence first.** Every raw capture is an immutable source record: source, external message/package
id, sender or package, received_at, encrypted raw body and parser version. It is never mutated; parsers
are re-run from it when they improve. Candidates and canonical rows point back to it, so "why does
Jarvis think this?" always has an answer.

**Deterministic parsing first.** A versioned parser registry — sender domain plus subject template for
email, package plus notification-text template for Android — extracts amount, direction, account/card
last4, merchant, reference and time into a candidate with a confidence. The LLM may only enrich
(canonical merchant, suggested Head); it never supplies an amount, and the ingestion path has no write
tools.

**Match, don't duplicate.** Candidates are matched into one canonical transaction: a reference id is the
strongest key, then account/card last4 plus amount within a tight time window, then amount plus local day
plus fuzzy merchant. Only a strong match merges automatically; medium matches are staged; evidence rows
never count in reports. Idempotency is the source record, so a re-sync cannot double-book.

**Classify before counting.** A canonical row is an expense, refund, income or transfer. Transfers
(credit-card bill payments, own-account moves) are never spending; refunds reduce spending rather than
becoming income; failed or declined payments, OTPs, payment requests, promos and EMI conversions never
auto-book. Credit-card purchases count as expenses when charged; the card bill payment is a transfer.

**Human review is the gate.** Auto-book only a trusted sender/package template where amount, direction
and account/card identity are present and dedupe is strong. Everything else — LLM-derived rows, missing
identity, an ambiguous merchant, a medium match, a statement import — is staged for review and appears
in the Money review strip. Review decisions materialise through the finance domain's own service, and
Assistant-originated writes stay undoable and audited.

**Gmail.** Reuse the owner's existing Google OAuth client with a **separate finance connection** that
requests only `gmail.readonly`; Calendar's connection and consent stay untouched, and the scope addition
costs one re-consent. The owner's Gmail filters apply a finance label, and Jarvis reads only that label,
incrementally from a history watermark on the scheduler, with no send, modify, labels or settings
scopes. Polling is the v1 transport; `users.watch` plus Pub/Sub is rejected as extra GCP setup and
renewal work for one mailbox. The refresh token is encrypted at rest through the existing Fernet/HKDF
seam, `invalid_grant` and password-change revocation drive the existing reauth-banner lifecycle, and
disconnect deletes the credential. The same parser and matcher core runs over IMAP with an app password
as the fallback transport if the restricted-scope policy becomes hostile.

**Android.** A `NotificationListenerService` filters on-device to an allowlist of bank/UPI packages and
uploads only the filtered texts, package and timestamp over the existing device-token auth; the whole
notification stream never leaves the phone. It is best-effort: no backfill before the grant, and gaps
after force-stop or OEM battery kills. SMS read is opt-in and only in the personal Firebase App
Distribution build, filtered on-device by bank sender id; a Play build omits SMS, because Play's SMS
policy would require default-handler status or the "SMS-based money management" exception and make
expense capture the app's promoted core feature. That is a distribution decision for the Android ticket,
not a reason to widen v1.

**Prompt-injection containment.** Email and notification text is data, never instructions: deterministic
rules produce the facts, the LLM enriches only, the ingestion path holds no write tools, enrichment
input is delimited and truncated, raw bodies never enter the Conversation unless the owner asks for the
evidence, and the existing audit/telemetry seams record the run without storing raw content.

**Privacy and retention.** Raw source bodies are encrypted at rest through the Fernet seam, never
logged, retained only as long as needed to explain a transaction, and purged on disconnect and by the
existing retention seam. Only canonical transactions and their derived fields feed reports; the
Conversation reads canonical rows, not raw mail.

## Rejected alternatives

- **Reading the whole inbox or forwarding all mail.** It increases blast radius and parsing noise for no
  product need; the label is the contract between the mailbox and the ingestion job.
- **Reusing the Calendar connection's scopes.** Calendar's grant would widen to mail, and one token would
  entangle re-consent and reauth for two unrelated features.
- **Gmail push via `users.watch` and Pub/Sub.** It adds GCP resources and a seven-day watch renewal for a
  single mailbox that polling already covers.
- **LLM-first extraction.** An LLM can invent an amount or merchant from attacker-controlled text and is
  itself an injection surface; the amount must come from deterministic rules.
- **Auto-booking every candidate.** Duplicates, transfers, refunds, failures and card-bill payments would
  inflate spending; review is the deliberate cost of trust.
- **Storing mailboxes or SMS corpora wholesale, or backfilling on connect.** Maximum sensitive data for
  no product need.
- **SMS in a Play-distributed build now.** Play's policy would force default-handler status or a
  promoted money-management use case; the notification listener already covers the non-email UPI path,
  and SMS can follow only when the distribution decision is made.

## Consequences

- The core ledger ticket stays small: manual and Assistant capture, ledger, Available, task budgets. The
  capture tables, cursors and mail connections arrive with the Gmail and Android tickets and their own
  migrations.
- Capture runs as watermark-driven scheduler work with per-pass caps and per-user commits; it never makes
  a network call inside a write transaction (SQLite has one writer), and a missed pass self-heals.
- The review strip is a real product surface, not a debugging screen: it shows the suggested Head and the
  source evidence, accepts with one tap, and nothing is silently guessed.
- Dedupe quality is product-visible. The strong/medium/weak matcher policy is pinned by tests over a
  fixture corpus, and parser versions keep stored fields traceable.
- Policy risk is named rather than hidden: the personal-use restricted-scope exemption, OAuth
  consent-screen status and Play's SMS policy can change. The IMAP/app-password fallback and the
  feature-flagged no-SMS Play build keep capture portable.
- Operations reuses the existing secret path for the OAuth client and refresh token; connect and
  disconnect live in the finance connection UI; there is no new service, queue or database.

## Status

Accepted 2026-10-30.

## Addendum #1 (2026-10-31): v1 ships phone capture only; Gmail is deferred

The owner simplified Money v1 after the finance release: **email reading is out of scope** — most
expenses arrive as phone messages, the rest can be added manually, and email can improve later. The v1
product therefore captures **Android notifications** (and optional bank SMS in the personal build) and
reads nothing from Gmail.

The decision above is unchanged minus the mail transport: immutable encrypted source records, versioned
deterministic parser templates, matcher/dedupe, trusted-complete auto-book, the human review gate and the
device-token ingest route all stay, and phone capture (#331) already exercises that pipeline end to end.

Removed in #333: the separate `gmail.readonly` connection and its OAuth routes/config, the mail client
and scheduled sync job, the Gmail/email parser templates, the `/mail/*` REST surface, the
`finance_mail_connections` table (a tombstone migration drops it), and the Money page's Connect-Gmail
card. The transaction `source` column keeps its `gmail` enum value so a future implementation needs no
ledger migration.

Reviving Gmail later is a new ticket against this same design, not a rewrite: restore the mail
connection + sync path, add the restricted scope and redirect URIs in the Google Cloud console, and feed
the unchanged pipeline. The evidence-first and review-gate decisions stand for every capture source; only
the Gmail transport is deferred.

## Addendum #2 (2026-10-31): bank SMS are matched by their DLT header; the import cursor is versioned

The first two releases of the one-time SMS import (v0.3.2, v0.3.4) reported *no bank transaction
messages found* on a phone holding thousands of them. The bug was in the allowlist gate, not the
parsers: both the on-device filter and `parsers.normalize_sms_sender` stripped only a hand-written list
of DLT operator prefixes (`VK-`, `AD-`, `JD-`, …). Real Indian sender ids are
`<two-letter operator>-<six-char header>-<type>` — `AD-HDFCBK-S`, `JX-ICICIT-S`, `VA-DOPBNK-G` — so the
operator code outside the list and the trailing `/T`/`/S`/`/P`/`/G` type suffix both survived, leaving
e.g. `HDFCBK-S`, which is in no allowlist. Every real bank SMS was dropped before parsing. The shared
Kotlin↔backend contract fixture had modelled the shortened `VK-HDFCBK` form, so both suites passed
while the product matched nothing.

The decision above is unchanged; the sender gate is corrected:

- **Normalise to the six-char header, not the prefix.** Both sides reduce
  `[operator-]header[-type]` to the header before the allowlist; a non-DLT id (phone number, short
  code) is returned untouched and stays unallowlisted. The allowlist is keyed by headers and now
  includes the headers actually seen in production inboxes (`ICICIT`, `UTKSPR`, `DOPBNK`, `IPBMSG`)
  beside the existing HDFC/ICICI/SBI/Axis/Kotak ones.
- **The shared contract fixture carries real DLT sender ids** (including the `/G` government-suffix
  shape and unknown operator codes), so phone/server drift fails a suite instead of shipping.
- **Merchant extraction accepts ISO-dated card alerts** (`… At MERCHANT On 2026-10-31:…`), so the
  provider text "To Block" boilerplate can no longer be picked up as the merchant.
- **The one-time import cursor is versioned.** Its preference keys carry a filter version
  (`…_v2`); bumping the suffix after a sender/allowlist fix makes the next import re-scan the window
  instead of resuming past rows the stricter rules wrongly skipped. Re-scans are safe: the device queue
  dedupes by external id and server ingest is idempotent.

Phone-only capture, evidence-first parsing and the review-only (never auto-book) rule for imported
history are unchanged. _(Superseded by Addendum #3, which makes imported history use the
live-capture confidence gate.)_

## Addendum #3 (2026-10-31): imported history uses the live-capture confidence gate

Addendum #2's importer was deliberately review-only: every imported item was marked
`stage_only` and the pipeline forced it to stage. The owner overrode that after using it: **if
the parse is confident, book the history** — the same trust rule live capture already uses —
instead of making a year of spending wait in a review queue. Reusing the existing gate (no new
confidence service) is the decision:

- An imported item auto-books under exactly the live-capture rule: allowlisted deterministic
  parser, `trusted`, amount present, account/card identity present, and no medium/strong-
  duplicate ambiguity (a strong match merges instead of booking twice).
- Lower-confidence imports still stage with the "Imported from your message history" note:
  truncated alerts ("Sent Rs.97000.00" with no account/merchant), missing account/card
  identity, possible duplicates and `unknown` classifications. Nothing becomes a model guess.
- `stage_only` on the wire no longer weakens the gate: it is accepted as an import marker and
  shows up as the "Imported from your message history" note when an item stages; it is not
  persisted on booked rows (a booked import looks like any other `source=sms` transaction).
  The Android copy says clear spends book and uncertain ones wait in review.

Two classifier gaps had to be closed before auto-booking history was safe, both found by
adversarial review of the real inbox: card **statement/bill summaries** (ICICI "Statement is
sent … Total of Rs X … is due", HDFC "Total due amt", Utkarsh "TAD/MAD") are `ignored` as
non-material, and **outgoing transfers** (IMPS/NEFT/RTGS, "to a/c 1234", account-to-account
credit phrasing) classify as `transfer` so they never count as spending. Promotional senders
(DLT `-P`) are dropped on both sides, and a promo message that also says "spent" is `unknown`
(staged) instead of auto-booked. The same commit extracts the visible card/account last digits
from the forms real alerts use (`Card 9649`, `SuperCard 0618`, `XX947`) so the completeness
gate is not needlessly tripped.

Measured on the owner's 12-month inbox (4,807 rows, 2,192 transaction-like messages by a replica
of the on-device filter): 1,677 (77%) book automatically under this gate (1,559 expense,
113 transfer, 5 refund), 490 stage for review (366 expense, 5 transfer, 119 unknown) and 25 are
evidence-only — versus 2,192 staged rows under the old review-only rule.

## Addendum #4 (2026-11-16): phone capture removed; Money reads Gmail

Phone and SMS capture are deleted (#351): the Android notification listener, SMS receiver and
one-time SMS import, the `POST /api/finance/device/ingest` route and the device parser registry.
Addenda #1–#3 describe code that no longer exists; their decisions on the shared pipeline (evidence
first, the trusted-and-complete auto-book gate, human review) still stand. Email becomes the only
automated source (spec #350). The evidence store, candidates, import cursors and review surface are
kept, and `phone`/`sms` stay valid source values so existing rows remain legal. How an LLM extracts
fields from email while code verifies them is decided in #354.

The Gmail search is composed by Jarvis, not by a label contract (this supersedes Addendum #1's
`Jarvis/Finance` label): the window plus `from:` a curated bank/card/merchant/investment allowlist OR
finance keywords. The allowlist only decides what is read, never what is trusted. The first connect
now backfills six months (this supersedes the no-backfill rule above), paged newest first and capped
per scheduler pass, then switches to `history.list` from a stored watermark with a capped query
re-scan when Gmail's history expires. Each message is stored as immutable evidence with its
DKIM-authenticated signing domain and PDF attachment metadata (#353).

Amendment (2026-11-19, #523): the import window is now 24 months (`BACKFILL_WINDOW`). The broad query
(allowlist OR keywords) still covers only the first six months (`BROAD_QUERY_WINDOW`); older mail is
read from the bank/card sender group only, and trust still comes from DKIM at processing. Existing
connections extend backward once from their current window start (newest first, the same per-pass
caps and pre-triage, spread across scheduler passes) while the incremental watermark stays untouched,
so nothing arriving meanwhile is lost. Why: production held six months, so annual memberships and card
fees had no prior cycle for the recurring detector and 12-month trends had half their history. Cost:
a one-time batch of extra extraction model calls on the owner's own LLM provider.

## Addendum #5 (2026-11-16): AI reads, code verifies

Deterministic templates are no longer the extraction path; the rule "the LLM never supplies an
amount" becomes **"the LLM proposes; code proves it from the evidence"** (#354).

- **Read.** The extraction-tier model reads one stored email (no tools, delimited and truncated
  to 6k characters, with a system prompt that calls it untrusted data) into a strict schema:
  kind, amount and balance *as written*, debit/credit, last-4 + institution, counterparty,
  merchant, date, reference, and the suggestion (title, Head, tags, type, place, confidence, an
  optional question with ≤ 3 reclassify-only answers). Receipts carry their total and items.
- **Verify (code).** The amount and any available balance must be stated in the body as the same
  integer-paise value under tolerant Indian formatting, next to a currency marker or written like
  money — a bare integer (last-4, a reference) is never proof. Money-moving mail needs a DKIM
  domain on the single bank allowlist (`capture/trust.py`; subdomains match, look-alikes and ESP
  signatures do not; mail without Gmail's own `Authentication-Results` has no DKIM domain).
  Platforms are trusted only for their investment confirmations, which book only when they pair
  with a captured bank debit that reads as investing. Last-4 digits and references are kept only
  when they appear in the body. OTPs, statements (CAS holdings: Addendum #6; card statement facts: Addendum #9), declines, promos and `other` are
  evidence only; a promo that says "spent" can only stage.
- **Book.** Unproven amount or sender → evidence only: no row, not even one to review. Proven →
  the shared pipeline: payee rule before the model's suggestion, Head names mapped onto existing
  Heads (never created), account discovered by institution + last-4, dedupe by reference → account
  + amount + day → fuzzy (medium stages). **Posted** only when proven + trusted + an account +
  confidence ≥ 0.75 + a type that agrees with debit/credit + no possible duplicate; otherwise a
  `needs_review` row with one question (the model's, else a deterministic one) that counts nowhere
  until answered. This replaces the separate review queue as the place staged items live.
- **Contained.** The model call is never inside a write transaction, each record commits on its
  own, a failing record retries three passes then turns `failed`, and audit/telemetry carry kinds
  and flags, never bodies. The structured reading is stored Fernet-encrypted with the model and
  prompt version so reparse and receipt enrichment never re-read raw mail they do not need.

**Hardening after security review (same ticket).** Presence is not proof when a body states
several amounts, so the amount must also be **anchored**: each transaction verb points at its
nearest money figure, and with more than one rupee figure in the body an amount no verb points at
(or one of several pointed at) stages. The verb also decides debit/credit over the model. Last-4
digits need a masked/ending context; references need ≥ 8 digits and the same amount to merge;
matching is by money flow, not exact type; OTP and failure language in the body override the
model. **A newly discovered account never books**: its rows wait for one per-account question
("Is HDFC Bank ••2210 yours?"), whose answer confirms (or archives) the account and settles them.
Investment pairing posts a waiting debit only when its open reasons are type-only.
A re-review tightened three more points: amount labels in table layouts anchor too, and with
several figures every figure but the amount must be explained by a balance / limit / outstanding
word; money coming in books only on a bank credit verb outside the sender-controlled payee and
remark text; and safety footers or statement boilerplate never triage a genuine alert away.

**Cost.** Deterministic pre-triage settles what code already knows with no model call: senders on
no allowlist, OTPs, statement notices, marketing subdomains without a transaction verb, and mail
with no money figure. What the model reads is stripped of boilerplate and capped (2,500 / 4,000
characters), and the system prompt plus the owner-context block form a byte-stable prefix for
provider prompt caching; only the per-email part carries the random delimiter nonce. One pass reads
up to 150 emails or four minutes with four calls in flight, newest first.

## Addendum #6 (2026-11-16): CAS statements become holdings, not ledger rows

Monthly CAS emails (#359) are the one place Jarvis opens an attachment.

- **Trust.** A CAS is believed only when its DKIM domain is on a separate CAS allowlist
  (`capture/cas.py`: NSDL, CDSL, CAMS, KFintech, MF Central). It is not added to, and does not
  widen, the bank allowlist in `trust.py`: a CAS can never move money in the ledger, it only
  replaces the owner's holdings snapshot.
- **The PDF is transient.** Attachment bytes are fetched on demand through `gmail_client` (still
  the only Google boundary), outside any write transaction, decrypted and read in memory with
  pypdf, and discarded. Only the parsed holdings and a per-statement state row are stored.
- **The passwords are write-only secrets, one per scope.** Depository (NSDL/CDSL, usually the
  PAN) and registrar (CAMS/KFintech, owner-chosen) passwords are stored Fernet-encrypted through
  the capture seam, exactly as typed; reads say only whether each is set. A statement tries its
  own scope's password, then the other's. A missing or wrong password is a visible state the
  owner fixes in the settings drawer; saving a password retries those statements.
- **A partial statement cannot shrink the snapshot.** One that is not whole-PAN, or has rows it
  could not prove, and would drop more than half a scope's rows or value is kept as `suspect`;
  the previous snapshot stays.
- **Code proves every number.** Holdings come from a deterministic parser; a row is kept only when
  its ISIN check digit is valid and units × price = value from adjacent columns. No model supplies
  a holding; a row that cannot prove itself is counted and dropped, and a statement with no
  provable rows never replaces the snapshot.

## Addendum #7 (2026-11-16): rules decide own money before the model's type

Self-transfers, card-bill payments and investment platforms are decided by deterministic rules
(`capture/own_money.py`, #355) before the model's suggested type is trusted; the model's type
stands only when no rule fires, and an owner's payee rule with a type wins over every rule. A rule
answers the model's type doubts exactly as a payee rule does, but never the money proofs (amount,
sender, account). Two trust decisions: **a payment to the owner's own name is never booked as a
transfer on the name alone** — it needs the alert to name another own account, or its other leg
to pair; otherwise it asks. And **equal amounts alone never make a transfer**: pairing joins only
two legs each already typed `transfer` by their own evidence. Paired legs are one ledger row (the
debit, with `counter_account_id`); the credit's evidence moves onto it.

## Addendum #8 (2026-11-19): cashback is a code-proven flag on a refund

A credit on a credit card used to book as an ordinary `refund`, so cashback lowered whatever Head
capture suggested and card value could not be counted per card. A refund now carries a `cashback`
flag (#527). Like every money fact here, the model only proposes: `capture/cashback.py` sets it only
when a single sentence of the bank's own alert ties cashback, a reward-points redemption or a fee
reversal to the credit itself (credited / reversed / redeemed / refunded). Offer and promo wording
and safety boilerplate never qualify, and neither does a debit or a payment received. The flagged
row stays a refund on the card account that was credited, so it still lowers total Spent, but it is
attributed to no Head: capture leaves `head_id` empty and every per-Head figure excludes the flag.
The owner can flip it on a refund (a retype away clears it), and a one-time backfill flags rows
booked before this change from their stored evidence without touching any other column.

## Addendum #9 (2026-11-19): card statements are read for facts; the Statement identity is a write-only secret

Addendum #5 said statements were "left for CAS". That stands for **holdings** (Addendum #6), but a
monthly **credit-card** statement from a DKIM-trusted issuer (HDFC and ICICI first, `capture/trust.py`
domains) is now read too (#528), because it states what no transaction alert does: the fees charged
(annual or renewal fee, late fee, GST), the cashback or rewards credited, the reward-points balance,
and the cycle's total and minimum due. It follows the CAS pipeline exactly: queued from the email
pass's statement hook, the PDF fetched through `gmail_client` outside any write transaction, opened
and read in memory with pypdf, discarded. Only the figures and a per-statement state row are stored
(`finance_card_statements`, keyed to the card account), never the bytes or any statement text.

- **A statement never books.** It writes facts, not ledger rows. Its fee and cashback lines are
  matched, when read, to the rows alerts already captured (cashback-flagged refunds from #527, fee
  expenses: same card, same amount, within five days, each row once) so nothing counts twice. A fee
  line suggests the card's yearly annual-fee Bill (`account_id` = the card). Reward points are a
  balance only: there is no reward-rate or points-value model.
- **Code proves every number.** A deterministic parser per issuer keeps an amount only when the text
  states it, the minimum due is not above the total due, and a cashback credit passes the same
  sentence test as an alert (`cashback.py`). A statement with no provable total due and cycle is not
  read. No model sees statement text; if one ever does, only `untrusted()`-wrapped text may reach it.
- **The Statement identity is a secret the owner types in Money settings.** First name, last name,
  date of birth, PAN and optionally each card's last four digits are stored as one Fernet-encrypted
  blob through the capture crypto seam, exactly like the CAS passwords. The API is write-only: a read
  says only which fields are set. The values are **never** stored in assistant memory, sent to the
  LLM, logged, put in a turn context, Pane or view, or returned by any API; a validation refusal
  names the field and never echoes the value. No capability reads or writes it.
- **Passwords are derived, tried in memory, and only the pattern id is kept.** Each issuer has a
  small table of known password patterns (`capture/statement_patterns.py`: name letters + DDMM of
  birth, card digits, PAN, ...). Candidates are derived in memory and tried against the PDF; the id of
  the pattern that opened it is stored per card account, never the derived password. A CAS opens by
  the PAN pattern when no CAS password was typed.
- **No pattern opens it: one quiet question per card.** The statement waits as `needs_password` (or
  `wrong_password` when the card's saved password failed) and the card asks once, in Money settings,
  for its own password, stored encrypted on the card. It is retried only when that password or the
  identity is saved: there is no retry loop. Passwords are typed in settings, never in the chat.

## Addendum #10 (2026-12-04): FASTag identity is read by the model and verified by code (#565)

Addendum #5 and #354 say the model reads and code verifies, but FASTag tolls were still decided by
code-side wording rules (`fastag.read` / `read_cued` / `read_recharge`: toll wording near the
amount, "recharge" wording that rules a toll out, exactly one plate in the body). ICICI changed its
toll alert footer twice, and each change broke those rules: the first added "recharge" advice
(`requeue-v3`), the second, around 26 Nov 2026, added "raise dispute/**recharge** links" and an
example plate in the UPI hint (`netc.MH01ES1234@icici`). Tolls were then booked as transfers into
the wallet, or fell through to the bank account.

FASTag now follows the same split as every other alert. The extraction states `fastag` (`toll` /
`recharge` / null) and `vehicle`; code verifies the sender (a DKIM bank), the amount, and that the
plate is written in the body outside a UPI handle, then the plaza, time and reference the same
way. The regex readers are deleted. A footer's wording can no longer decide what a mail is. The
cost is that the prompt carries one more bullet (`email-extract-v3`), and rows stored before v3
have no claim: the requeue never lets such a reading undo an already booked toll.
