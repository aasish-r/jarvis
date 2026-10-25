# Password reset emails a temporary password

## Context

Jarvis is a small self-hosted family app: one FastAPI process, SQLite, JWT +
bcrypt login, no third-party identity provider. Until now a forgotten password
had no recovery path short of editing the database. The owner asked for
**temporary-password semantics**, not the industry-default reset link: forgot
password, receive a password by email, sign in with it, and be forced to choose
a new one before the app is usable.

The reset flow also needs outbound email, which the repo did not have. It has no
transactional-email vendor, and the deployment is a single always-free-tier VM
([ADR-0033](0033-staging-environment-on-the-production-vm.md)), so the delivery
channel had to fit that shape.

## Decision

1. **Reset emails a temporary password, not a link.** `POST
   /api/auth/forgot-password {email}` always returns `200` with a generic
   message — it never reveals whether the address is registered. A delivery path
   must exist first (`SMTP_HOST`, or `EMAIL_OUTBOX_DIR` in dev); when one does, a
   hit generates a 16-character unambiguous temporary password, stores its
   bcrypt hash as the user's new password, sets `must_change_password = True`,
   `password_reset_requested_at = now`, and emails the plaintext temporary
   password to the account address. With no delivery path nothing is changed
   (item 6).
2. **The temporary password replaces the old hash.** There is no second
   credential and no reset-token table: the old password stops working the
   moment a reset is issued, which is the point of the owner's semantics.
3. **Login with a temporary password is scoped, not free.** The normal login
   endpoint still returns `{token, user}`; when `must_change_password` is set
   the token is short-lived (`PASSWORD_CHANGE_TOKEN_EXPIRY_MINUTES`, default 30)
   and carries `scope="password_change"`. Only `GET /api/auth/me` and
   `POST /api/auth/change-password` accept that scope; every other authenticated
   route answers `403 {"detail": "Password change required"}` — deliberately
   `403`, not `401`, so the SPA does not log the user out and can show the
   forced-change screen. The app is therefore unusable until the password is
   changed.
4. **Changing the password invalidates older sessions.** Changing it clears
   `must_change_password`, sets `password_changed_at`, and returns a full
   unscoped token. Sessions issued before `password_changed_at` are rejected, so
   a stolen old session cannot outlive the reset.
5. **Generic response plus a per-user cooldown.** Repeated requests inside
   `PASSWORD_RESET_COOLDOWN_SECONDS` (default 60) still get the generic `200`
   but send no new mail, so the endpoint is not an unlimited email gun.
6. **SMTP over env, no vendor.** Delivery goes through Python's `smtplib` using
   `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`,
   `SMTP_STARTTLS`, `SMTP_SSL`, sourced from Secret Manager like every other
   secret. A delivery path is either `SMTP_HOST` or the dev `EMAIL_OUTBOX_DIR`;
   with neither configured the reset is a **no-op** — the request still returns
   the generic `200`, but no temporary password is generated or stored (the old
   password keeps working) and a warning is logged, so an unconfigured
   deployment cannot lock anyone out. Development uses `EMAIL_OUTBOX_DIR`, which
   writes `.eml` files instead of sending.

## Why not an emailed reset-token link

A link is the safer industry default: the mail carries a short-lived, single-use
token, and a compromised mailbox cannot be replayed after the link is consumed.
But it needs a one-time token store or signed token, a link route, and a page
that asks the user to invent a password — three new surfaces for a small
self-hosted family app whose owner explicitly asked for "mail me a temporary
password". It also reintroduces a decision the user must make while locked out.
The temporary-password flow reuses the existing forced-change machinery (the
same `must_change_password` gate serves any future admin-initiated reset) and
keeps the email actionable with one sign-in. The cost is that the plaintext
password exists in the mailbox; that is accepted below.

## Why not a transactional-email vendor

The deployment target is one `e2-micro` on the always-free tier with a $0–1/mo
budget ([ADR-0033](0033-staging-environment-on-the-production-vm.md)). A vendor
adds an account, an API key, a second SDK and a billing relationship for what is,
at most, a handful of reset emails per year for a household app.
The owner already has a mailbox that can issue an app password. SMTP credentials
fit the existing Secret Manager → `load-env.sh` → `/etc/jarvis/.env` path with no
new infrastructure, and the dev outbox gives tests a delivery seam with no
network. If volume or deliverability ever matters, swapping the sender behind
`core/email.py` is a one-file change.

## Consequences

- **The operator must configure a delivery path** (`make secret-set` for
  `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, or
  the dev `EMAIL_OUTBOX_DIR`) and re-provision `load-env.sh` if it changed.
  Without one, `forgot-password` still answers `200` but issues nothing: no
  mail, no temporary password, and the password hash is left untouched with a
  warning in the logs — so an unconfigured deployment cannot lock users out. A
  *configured but broken* SMTP is different: the hash has already been replaced
  when the send fails, so a wrong host or credential can leave a user without
  the temporary password they need. The exact commands live in
  `docs/runbook/deployment.md`.
- **The temporary password travels in plaintext in an email** and sits in the
  mailbox and the mail server's logs. The mailbox is now part of the account
  security boundary; an attacker with mailbox access can reset the account. The
  short change-token lifetime and `password_changed_at` invalidation bound the
  window after the user signs in, but not the mailbox exposure.
- **No rate limiting beyond the per-user cooldown.** The endpoint is
  internet-reachable and unauthenticated; it is protected only by the generic
  response, the 60-second per-user cooldown, and SMTP provider limits. There is
  no per-IP throttle or captcha. Accepted for a small single-household
  deployment; revisit if the API is ever multi-tenant.
- **Requesting a reset locks the account until the new password is set** (when a
  delivery path is configured). Any caller who knows a registered address can
  invalidate that user's password by triggering a reset (a denial of service by
  design). The owner accepted this: the cooldown bounds the mail, and the
  affected user recovers by using the temporary password.
- **Email delivery is best-effort.** `send_email` returns `False` on SMTP
  failure rather than failing the reset request, and the temporary password is
  never logged, so a delivery failure is only visible as a warning and a
  password the user never received. Retrying the reset after the cooldown
  recovers.
- **Request latency does not reveal account existence.** A reset miss (unknown
  address, cooldown, or no delivery path) spends one dummy bcrypt generation so
  it costs the same as a hit; the hash also runs off the event loop so a burst
  of unauthenticated reset requests cannot stall it.
- **Paired Android device tokens are not revoked by a password reset.** Device
  tokens are long-lived credentials issued by the wellbeing pairing flow, and
  `password_changed_at` only invalidates JWTs; a paired device keeps working
  until it is unpaired in the wellbeing domain. Device revocation on reset is a
  separate change.
- **One more credentialed integration on the VM.** Staging shares the SMTP
  secrets so the flow can be exercised before release; a staging reset sends a
  real email.

## Alternatives rejected

- **Emailed reset-token link** — safer against mailbox compromise and the
  industry norm, but needs a token store, link route and set-password page, and
  asks the locked-out user to invent a password before they can get in. Rejected
  in favour of temp-password semantics the owner asked for.
- **Transactional-email vendor** (Postmark/SendGrid/Resend SDK) — better
  deliverability and analytics; an account, API key, SDK and billing for a few
  emails a year at a $0–1/mo budget. SMTP is a smaller dependency.
- **Admin-only manual reset** (operator resets the password on the VM / via a
  CLI) — needs no email at all, but leaves the owner dependent on whoever has
  SSH access and does not work when the owner is the locked-out user.
- **Magic-link / passwordless login** — larger change to the auth model,
  contradicts the existing password+JWT design, and does not meet the requested
  temp-password semantics.

## Status

Accepted 2026-10-25.
