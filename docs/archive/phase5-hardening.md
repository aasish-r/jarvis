# Phase 5: Hardening

## Goal
Security and account-lifecycle features that become necessary once the app has real family users beyond the initial admin. Not user-visible "features" — foundations that prevent account lockout and tighten the trust model.

## Components
| Component | Description | Status |
|-----------|-------------|--------|
| Password Reset | Email-based reset flow with hashed, time-limited tokens | `not started` |
| Account Recovery | Fallback path for self-hosted admins when email isn't configured (CLI reset) | `not started` |

## Password Reset — Scope Sketch

**Why this isn't in Phase 1:** bcrypt is one-way (see `backend/app/core/auth/service.py`), so forgotten passwords cannot be recovered — only replaced. For Phase 1–4 the workaround is direct DB access by the self-hosting admin. That stops scaling once non-technical family members have accounts.

**Minimum viable flow:**
1. `POST /auth/password-reset/request` — takes email, always returns 200 (don't leak account existence), sends email if user exists
2. New table `password_reset_tokens(user_id, token_hash, expires_at, used_at)` — token itself is hashed at rest, same reasoning as passwords
3. `POST /auth/password-reset/confirm` — takes raw token + new password, validates expiry + single-use, calls `hash_password` and overwrites `users.password_hash`
4. Frontend: `/forgot-password` and `/reset-password?token=...` routes

**Hidden dependency: email delivery.**
Jarvis has no email infra yet. Options:
- SMTP via env config (works with any provider: Gmail app password, Fastmail, Postmark)
- Transactional email service (Resend, Postmark) — simpler but adds a vendor
- Self-hosted friendly: default to SMTP, document Postmark as alternative

**CLI fallback for self-hosted admins:**
A `make reset-password EMAIL=x@y.com` target that generates a new random password and prints it. Unblocks account recovery without requiring email to be configured — important for the family-edition deployment model.

## Non-Goals
- 2FA / MFA — out of scope for family self-hosted use
- OAuth / social login — explicitly rejected in Phase 1 decisions
- Session invalidation on password change — worth doing but separate ticket

## Open Questions
- Email provider default? SMTP for maximum flexibility, or Postmark for zero-config?
- Token TTL — 1 hour typical, but family users may not check email quickly; consider 24h
- Rate limiting on `/password-reset/request` — currently no rate limiting anywhere in the app
