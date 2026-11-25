# Private facts live in Memory; statement passwords are derived from learned recipes

Supersedes [ADR-0055](0055-money-capture-is-evidence-first-and-human-reviewed.md) Addendum #9's
"Statement identity" and "one quiet question per card" bullets (#543). The rest of Addendum #9 (a
statement never books; code proves every number) stands.

## Context

Locked card statements, loan reports and CAS PDFs were opened with passwords derived from a
**Statement identity**: a write-only Fernet blob (first name, last name, date of birth, PAN, card last
fours, mobile) typed into Money settings, tried against a hand-written per-issuer pattern table. When no
pattern opened a PDF, the bell sent the owner to Money settings to type the statement's password. The
owner expected Jarvis to already know these details, to work out an unknown issuer's format itself, and
to ask only for the one detail it lacked. The facts sat in a form outside "What Jarvis knows", formats
could not be learned, and the question asked was the password, not the missing fact.

## Decision

- **A private fact is a Memory.** Memory gains the category `private`. A private row holds one field
  from a fixed vocabulary, an optional scope, a non-secret label in `text` ("Date of birth", "HDFC
  Regalia card") and the value only in `value_encrypted`:

  | field | scope |
  | --- | --- |
  | `first_name`, `last_name`, `date_of_birth`, `pan`, `mobile` | none |
  | `card_last4` | the card account id |
  | `customer_id` | the institution name |
  | `statement_password` | the card or loan account id, or `cas:depository` / `cas:rta` |

  CHECKs hold the vocabulary and the shape (a private row has a field and a value, no other row has
  either), and a partial unique index allows one active fact per owner, field and scope.
- **One module touches the value.** `backend/app/domains/memory/private.py` is the only reader and
  writer: `set_private` (validates, normalizes, encrypts; replacing a fact forgets the previous row and
  inserts a new one, so the memory restore path is its Undo), `forget_private`, `private_state` (labels
  and set-flags; decrypts nothing) and `private_values` (decrypts into `PrivateFacts` for in-memory
  password building; its `repr`, `str` and `format` hide everything). A refusal names the field, never
  the value. **No value is ever logged, returned by an API, put in an exception, a view, a Pane, a turn
  context or a prompt, or sent to the LLM.** Reads say "known".
- **One secret seam.** `encrypt_secret` / `decrypt_secret` move to `backend/app/core/secrets.py` (same
  HKDF salt and info, so existing ciphertext decrypts); `finance/capture/crypto.py` re-exports them.
- **Formats are token recipes, shared by every owner.** `statement_formats` is a global table: `issuer`,
  `kind` (card / loan / cas), `recipe` (a list of token names such as `NAME4_UPPER`, `DDMM`,
  `CARD_LAST4`), `label`, `source_url`, `origin` (seed / research / learned), `status` (candidate /
  verified / failed), `researched_at`, `verified_at`. A recipe holds no personal data, so it is not
  owner-scoped. The seed recipes are the existing pattern table re-expressed in code
  (`capture/recipes.py`); a web-researched recipe is stored as `candidate` and becomes `verified` only
  when it opens a real PDF; an issuer is researched at most once a week; a password the owner types that
  a recipe built from their facts rebuilds teaches that recipe (`learned`) and is not kept.
- **A locked statement records what it waits on.** `finance_card_statements`, `finance_loan_reports` and
  `finance_cas_statements` gain a nullable `waiting_on` JSON: `{need: "fact", field, scope}` or
  `{need: "password", account_id | cas_scope, tried: [{format_id, label, source_url, fields_used}]}`.
  It never holds a value.
- **The bell asks for the missing fact, then (last) the password.** One `statement_unlock` item per
  missing `field:scope` however many statements wait on it, and one per locked account (or CAS scope)
  for `need: password`, answered in place through `POST /api/finance/unlock/fact` and
  `POST /api/finance/unlock/password`. Neither echoes a value. The shapes are in
  `backend/app/domains/finance/capture/unlock_contract.py` and mirrored in `frontend/src/types/finance.ts`.
- **Web research sees only the issuer and the document kind** (`FormatResearcher.research(issuer,
  kind)`), never a user id, a fact or a filename, and returns recipes, never passwords.

## Consequences

- Migration `2026_11_23_private_facts_and_statement_formats` moves every owner's Statement identity,
  every account's `statement_password_encrypted` and both CAS passwords into private facts. A saved
  card last four becomes `card_last4` on the card account with those digits (or on the one card with no
  digits when exactly one number is left); a number that fits no card is not moved, and the bell asks
  for it when a statement needs it. The old columns stay, unused, and are dropped in a follow-up; the
  downgrade deletes private facts and the format store and reads the untouched old columns again.
- `MemoryCreate` / `MemoryUpdate` cannot set the category `private`; a private fact is written only
  through `memory/private.py` (`PUT /api/memories/private`, the bell's fact answer, or
  `memory.remember` when the owner states one in the Conversation). Routers that edit or restore
  memories must keep a private row's category, and restoring a replaced fact must forget its successor
  (the unique index admits one active row).
- Validation errors from the request bodies that carry a value hide the input
  (`hide_input_in_errors`, `repr=False`); a router that returns validation details must not echo
  `input` for these bodies.
- The Statement identity form, the CAS password card, `PUT /statement-identity`, `PUT /cas-password`
  and the `finance_statement_password` bell type are retired by the rest of #543.

## Addendum (2026-11-25, #547): the owner sees a value on tap

"Never returned by an API" bundled two rules: keep a value from the model, and keep it from the owner
who typed it. The second bought little in a single-user app and cost the one check the owner needed
when a statement wouldn't open. It is replaced by: **a value is never shown to the model or anywhere
but its own row, on tap.**

- Two reads return a value, one at a time: `POST /api/memories/{id}/reveal` (one active private row of
  the owner) and `POST /api/finance/unlock/reveal` (the password one tried format builds now from the
  owner's current facts and that format's recipe; nothing is stored). Both answer `Cache-Control:
  no-store`, no capability calls them, nothing logs a value, and their models hide it in `repr`. No
  endpoint lists values.
- The value appears only in the row that asked for it (Settings › Memory, or a bell item's "Jarvis
  tried" line) behind Show. One value is shown app-wide at a time, and it hides after 30 s, on Hide,
  on a tab switch or on leaving the page. The client keeps it in component memory only, never in the
  query cache or browser storage.
- Still never: a View Component, the Pane, a turn context or system prompt, a stored message, action
  or audit row, a log line, or the LLM. Asked for a value, the Assistant points to Show in Settings ›
  Memory. `test_private_fact_leaks.py` covers both reads.
- No password prompt or other confirmation before showing (the "Powerful but simple" rule); the
  signed-in session is the gate, as for every other owner read.

## Status

Accepted (2026-11-23).
