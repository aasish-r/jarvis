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
