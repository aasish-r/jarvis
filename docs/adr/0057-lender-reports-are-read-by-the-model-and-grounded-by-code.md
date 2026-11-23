# Lender reports are read by the model and grounded by code

## Context

Loan accounts (#541) take their figures from the lender's own report: a valuation or statement PDF mailed
by the lender. The first tracer read one lender's layout (Bajaj Finserv's loan-against-securities report)
with a deterministic parser, and `finance_loan_reports` was shaped around it. Every lender lays its report
out differently, the owner may hold any kind of loan (home, personal, vehicle, gold, a credit line), and a
parser per lender is work that never ends and breaks silently when a layout changes.

[ADR-0055](0055-money-capture-is-evidence-first-and-human-reviewed.md) says the LLM never supplies an
amount on the capture path. That rule exists because transaction mail is attacker-controlled text and an
invented amount would book money. A loan report books nothing: it states what is owed on an account the
owner already has, and the figures are printed in the report itself, so the model can be checked against
the source instead of trusted. Many reports are password-locked with the same derived-password scheme as
card statements (#528).

## Decision

- **One model call reads the report.** The PDF text of any lender's report goes to one model call, which
  returns the loan's figures (outstanding, sanction, interest, charges, EMI, next due date, rate, coverage,
  collateral value, limit or drawing power, shortfall), its loan kind, account reference, lender name and a
  short list of other `{label, value}` facts. There is no parser per lender.
- **Code, not the model, is the trust boundary.** Every amount, percent, account reference and lender name
  the model returns must be found in the source text or it is dropped; a fact whose value is not in the text
  is dropped. What survives is stored on `finance_loan_reports`; a field the report does not state is null.
  Secured and revolving figures (collateral value, coverage percent, drawing power) are null for a term loan.
- **Only a trusted signer creates or updates a loan.** The report must arrive in mail DKIM-signed by a bank
  on `BANK_DKIM_DOMAINS`, or by a lender on a short `LENDER_DKIM_DOMAINS` table in `capture/trust.py` (one
  line per lender: domain and display name). The account's institution and `lender` are the signer's display
  name, never the model's reading; the report's own `lender_name` is kept for display only.
- **Password-locked PDFs are opened in memory.** Candidate passwords are derived from the Statement identity
  by each lender's known password formats, as data in `statement_patterns.py` (the #528 card-statement
  mechanism); only the id of the format that opened it is stored. Passwords and identity are never sent to
  the model. When no candidate opens the PDF, the owner is asked once per loan account (`needs_password`,
  then `wrong_password`).
- **Body-only mail is skipped in v1.** A report must be an attached PDF.
- **Cost is bounded.** One model read per source record, at most 3 attempts (`attempts`), then `failed`.
- **Privacy.** PAN, email addresses and phone numbers are masked in the PDF text before it leaves; the rest
  of the loan report text goes to the model provider, as mail bodies already do. The PDF and its text are
  never stored.

## Consequences

- `finance_loan_reports` is generic (migration `2026_11_20_finance_loan_reports_generic`): `lender` widens
  to the signer's display name; `lender_name`, `loan_kind` (checked against `LOAN_KINDS`), `emi_minor`,
  `next_due_on`, `interest_rate_percent` and `facts_json` are added. Existing column names keep their place
  with generic meaning. `LoanResponse` mirrors them; `facts` is read by the Assistant, not shown as UI.
- Adding a lender is one line in `LENDER_DKIM_DOMAINS` and, if its PDF is locked, its password formats in
  `statement_patterns.py`; no code path changes.
- A figure printed in the report but misread by the model (wrong label for a right number) passes grounding;
  the newest report owns the account, so the next report corrects it, and the owner sees the figures beside
  the report's date.
- ADR-0055's "the LLM never supplies an amount" still holds for anything that books money; loan reports
  are the exception because they book nothing and every figure is checked against its source.

## Status

Accepted (2026-11-20).

## Addendum #1 (2026-11-23): card statements are read the same way (#543)

Card statements (#528) were read by a deterministic parser per issuer (`card_parsers.py`, HDFC and
ICICI only), so a card from any other bank got no statement facts. They now follow this ADR:

- **Any trusted bank.** A card statement PDF in mail DKIM-signed by any bank on `BANK_DKIM_DOMAINS` is
  queued (`card_statements.issuer_of`, and `triage.looks_like_loan_report` keeps it out of the loan
  reader). The statement's `issuer` is the signer's display name. Password formats come from the
  statement unlock resolver (ADR-0058); a bank with no seed format is researched.
- **One model call reads it** (`capture/card_reader.py`, mirroring `loan_reader.py`): a nonce-tagged
  prompt returns the period, statement and due dates, total and minimum due, reward points and the fee,
  GST and cashback rows. Before the call, card numbers, PAN, email addresses, labelled phone numbers
  and every private fact of the owner (name, date of birth, mobile, customer ids, typed passwords) are
  masked; no derived password or identity field ever reaches the model.
- **Code grounds every fact.** An amount survives only when the text prints that exact rupee figure; a
  minimum above the total is dropped; a date only when the text prints it, bounded by when the mail
  arrived; reward points only when printed. A fee or cashback row survives only when one printed row of
  the PDF holds both its description and its amount and code agrees with its kind from that row's own
  words: a credit is cashback only when `cashback.says_cashback` proves it (an offer or a debit never
  counts), and a fee is never a credit or a reversal. The card's last four digits are read by code, not
  by the model. A statement with no grounded total due and cycle is `not_statement`.
- **Cost is bounded**: each PDF that opens is read once per pass, and the first that reads as a
  statement wins; one that is not a statement (a terms leaflet) is only a low-ranked fallback, so a
  locked statement after it still asks for its password. A long statement shows the model its head
  plus the later fee, tax, cashback and reward-points rows within the same character budget, and
  grounding reads exactly that text. A total or minimum due of 0 is kept when printed; a fee or
  cashback row of 0 never is. A Gmail or model error costs one attempt (a model error after the PDF
  opened still records the format that opened it), and after 3 attempts the statement is `failed`.
- The owner's mobile is masked in every printed form (`+91`, `91` or `0` prefix, spaces or hyphens
  inside), whatever character precedes it.
- `ParsedCardStatement` and the stored `finance_card_statements` facts keep their shape, so
  `card_statements.card_facts`, the Bill value ledger and the fee suggestions read them unchanged; the
  old parser fixtures are kept as regression cases for the reader.

ADR-0055 still holds: a card statement books nothing and changes no ledger row; its fee and cashback
rows are facts matched at read time to rows alerts already captured.
