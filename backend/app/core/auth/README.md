# Auth

Email + password authentication for the Jarvis SPA and the wellbeing device
seam. This is a **core seam** (`backend/app/core/auth/`), not a domain slice:
every API route depends on it.

- Tokens: JWTs signed HS256 with `settings.jwt_secret`. Payload is
  `{sub, iat, exp}` plus an optional `scope` claim. Default lifetime is
  `settings.jwt_expiry_days`.
- Passwords: bcrypt via `hash_password` / `verify_password`.
- Revocation: every password change bumps `users.password_changed_at`, and
  `resolve_user_from_jwt` rejects tokens whose `iat` predates it.

## Endpoints

All under `/api/auth`.

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/register` | — | Create an account, return a normal token. |
| POST | `/login` | — | Return a normal token — or, when `must_change_password` is set, a change-scoped token. |
| POST | `/forgot-password` | — | Email a temporary password. |
| POST | `/change-password` | normal **or** change-scoped token | Verify `current_password`, set the new one, return a normal token. |
| GET | `/me` | normal **or** change-scoped token | Current user, including `must_change_password`. |
| PATCH | `/me` | normal token | Profile update. |

## Flow 1: normal login

`POST /api/auth/login` verifies the password and returns
`{token, user}` where `user.must_change_password == false`. The token has no
`scope` claim and every route accepts it.

## Flow 2: emailed temporary password + forced change

1. `POST /api/auth/forgot-password {"email"}` **always** responds
   `200 {"detail": "If that email is registered, a temporary password is on its way."}`.
   It never reveals whether the address exists. When no email delivery path is
   configured the reset is not issued at all and the account keeps its current
   password (see Email seam below) — the response is unchanged.
2. On a hit, `request_password_reset`:
   - respects the per-account cooldown (`settings.password_reset_cooldown_seconds`,
     default 60, measured against `users.password_reset_requested_at`): within
     the cooldown the response stays 200 but no new mail is sent;
   - generates a 16-character unambiguous temporary password
     (`generate_temp_password`);
   - stores its bcrypt hash, sets `must_change_password = true`,
     `password_changed_at = now` (retiring older tokens) and
     `password_reset_requested_at = now`;
   - queues the email on a FastAPI background task via `send_email`.
3. Login with the temporary password returns a **change-scoped** token:
   `scope = "password_change"`, lifetime
   `settings.password_change_token_expiry_minutes` (default 30). The response
   shape is unchanged; `user.must_change_password` is `true`.
4. A change-scoped token is accepted only by `GET /me` and
   `POST /change-password` (`get_current_user_allow_password_change`). Every
   other auth dependency — `get_current_user` and the combined JWT-or-device
   dependency — rejects it with **403** `{"detail": "Password change required"}`.
   It is deliberately 403 and not 401: the SPA logs out and redirects on 401,
   which would hide the forced-change screen.
5. `POST /change-password {current_password, new_password}` (new password min
   length 8) verifies the current password, stores the new hash, clears
   `must_change_password`, bumps `password_changed_at`, and returns a full
   `AuthResponse` with a normal token.

## Email seam

`backend/app/core/email.py` exposes `async send_email(to, subject, body) -> bool`.
It never raises and never logs the body (it can hold a temporary password):

1. `settings.smtp_host` set — deliver via `smtplib` in `asyncio.to_thread`,
   honouring `smtp_port`, `smtp_username`/`smtp_password`, `smtp_from`,
   `smtp_starttls` and `smtp_ssl`.
2. else `settings.email_outbox_dir` set — write a `.eml` file there (dev/test).
3. else — log a warning without the body and return `False`.

`email_delivery_configured()` reports whether either path exists. The reset flow
checks it **before** touching the password: with no delivery path configured,
`request_password_reset` returns `None` without replacing the hash, so the
generic 200 does not lock an account out of a password the user still knows (a
warning is logged). Only a configured delivery path changes the password.

The temporary-password message is built in `router.build_temporary_password_email`:
subject `Your Jarvis temporary password`, a greeting, the password, an
instruction to sign in and pick a new password, and a sign-in URL under
`settings.frontend_origin` when that setting is non-empty. It closes with a
warning that an unrequested reset means someone may have tried to reset the
password — the fix is to sign in with the temporary password and change it
immediately, never to ignore the mail (ignoring it leaves the temporary password
in place).

## Configuration

| Setting | Default | Meaning |
| --- | --- | --- |
| `jwt_secret` | placeholder | HS256 signing key; replace in every non-test env. |
| `jwt_expiry_days` | 30 | Lifetime of normal tokens. |
| `password_change_token_expiry_minutes` | 30 | Lifetime of change-scoped tokens. |
| `password_reset_cooldown_seconds` | 60 | Minimum gap between two temporary passwords per account. |
| `smtp_host` | `""` | Empty = SMTP disabled. |
| `smtp_port` | 587 | SMTP port. |
| `smtp_username` / `smtp_password` | `""` | Login credentials; login is skipped when the username is empty. |
| `smtp_from` | `Jarvis <no-reply@jarvis.local>` | From header. |
| `smtp_starttls` / `smtp_ssl` | `true` / `false` | Transport security. |
| `email_outbox_dir` | `""` | When set, captures email as `.eml` files instead of sending. |
| `frontend_origin` | `""` | When set, adds a sign-in URL to the temporary-password email. |

Database columns live on `users`: `must_change_password` (bool, not null,
default 0) and `password_reset_requested_at` (datetime, nullable). Migration:
`alembic/versions/2026_10_25_password_reset.py`.
