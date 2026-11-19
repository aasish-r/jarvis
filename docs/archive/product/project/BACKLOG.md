# Backlog

Deferred work that is not scheduled into a fixed phase. Pull items into a milestone via `superpowers:brainstorming` when timing makes sense.

---

## Guidelines AI prompt entry

**Captured:** 2026-05-22
**Source:** Sketch round for Phase 7 (Guidelines Domain), 2026-05-22
**Depends on:** Phase 7 (must ship manual `/guidelines` page first)

### Summary

Add free-text AI-prompt entry to the `/guidelines` page and the create-guideline modal.
User types a natural-language guideline (e.g. *"4h deep work weekdays, protect 12:30–13:30
for lunch, no meetings after 5pm"*) → Jarvis extracts N pending guidelines → user
confirms / edits / discards each one in a `pending review` preview card.

### Why this is backlog, not Phase 7

CONTEXT.md decision **D-17** for Phase 7 explicitly excludes AI / LLM dependency. The
locked phase scope is user-declared guidelines only. This capability was deferred during
the same context-gathering session (CONTEXT.md `<deferred>` section: *"AI extraction of
Guidelines from journal/Telegram text … future capability, plug into
`app/ai/extraction_pipeline.py` triage layer"*).

The sketch round on 2026-05-22 surfaced strong design preference for AI prompt as the
**primary** entry surface. To honor the locked Phase 7 scope without losing the design
direction, the AI work is pulled into this backlog with the canonical design preserved
in sketches 001-D and 003-D.

### Canonical design (already validated)

Variant D was selected from a 2026-05-22 sketch round (resting / thinking / extracted-preview / empty states for the page; AI prompt mode + manual disclosure for the modal). Sketches used real Jarvis Tailwind tokens. The sketches themselves were removed during the GSD-to-superpowers cleanup; recover from `git show 7e40162^:.planning/sketches/` if needed.

### Implementation hints (high-level only — discuss-phase will refine)

- **AI extraction service:** `app/ai/extraction_pipeline.py` already has the triage → single typed extraction pattern, and `app/ai/extraction_items.py` maps each item type to its input model. Add a `guidelines` item type (with its input model) that returns a list of `time_budget` + `rule` records keyed off the discriminated-union schema from Phase 7's `app/domains/guidelines/schemas.py`.
- **Status flow:** AI-created records start as `status: pending_review` (per CLAUDE.md); user confirm flips to `status: active`. Discard archives.
- **Audit:** every extraction call writes to `ai_audit_logs` (existing pattern).
- **API:** new endpoint, e.g. `POST /api/guidelines/extract` → `{ prompt: string }` returns `[Guideline]` in pending state. Confirmation reuses existing PATCH `/api/guidelines/{id}` to flip status.
- **Frontend:** new `<AIPromptBlock />` component used in two places (page header + modal default mode). Reuses pending-review card pattern from `frontend/src/components/PendingMealCard.tsx` (closest analog).

### Out of scope for this item

- Auto-extraction of guidelines from journal entries / Telegram messages (a separate, larger backlog item if the team wants it)
- Adherence metrics / weekly summary integration (already in Phase 11+ scope)

### Promotion checklist

- [ ] Phase 7 shipped + verified
- [ ] Confirm AI extraction is still the right next-step (vs other backlog)
- [ ] Use `superpowers:brainstorming` to lock decisions before planning
- [ ] Sketches 001-D and 003-D auto-load via the `sketch-findings-jarvis` skill — verify before planning

---

## Multi-account Google Calendar (Phase 8.1)

**Captured:** 2026-05-22
**Source:** Phase 8 smoke test — user requirement "connect calendars from multiple Google accounts" surfaced after single-account flow shipped.
**Depends on:** Phase 8 (must ship single-account first — schema, OAuth, and UI all assume one connection per user).

### Summary

Phase 8 ships **multi-calendar from one Google account** (e.g. primary + Family + Work-shared, all under `aasishrampalli1997@gmail.com`). True multi-*account* — connecting a personal account AND a separate work-domain Google account — is out of scope and surfaced as a gap during smoke testing.

The existing schema enforces one connection per user via `UniqueConstraint("user_id")` on `gcal_connections`. The OAuth flow's upsert blindly overwrites that single row, so a second `Connect` flow swaps accounts instead of adding one.

### What changes

**Schema (Alembic migration):**
- Drop `UniqueConstraint("user_id")` on `gcal_connections`. Replace with `UniqueConstraint("user_id", "email", name="uq_gcal_connections_user_email")`. Existing rows migrate cleanly (one row per user → still satisfies the new constraint).
- Add `connection_id` FK on `gcal_calendars` referencing `gcal_connections.id`. Backfill via single UPDATE (each user has at most one connection today, so the join is unambiguous). Update `UniqueConstraint` to `(connection_id, google_calendar_id)` instead of `(user_id, google_calendar_id)` — same calendar can legitimately appear under two accounts.

**Service (`app/domains/gcal/service.py`):**
- `connect(db, user_id, code)` → `connect(db, user_id, code) -> GCalConnection`: after exchange_code, look up `(user_id, email_from_creds)`. If row exists: UPDATE refresh_token + last_refreshed_at (re-auth flow). If row does not exist: INSERT new connection, fetch calendars, persist with `connection_id`.
- `list_events_for_day(db, user_id, d)`: iterate over **all** active connections for the user, fan out across each connection's selected calendars (D-07 already does the calendar-level fan-out — extend to span connections). Existing logic catches per-connection RefreshError independently.
- `disconnect(db, user_id, connection_id)`: scope disconnect to a specific connection, not all of the user's GCal data.
- `get_connection_status(db, user_id) -> list[dict]`: returns a list of connection statuses, not a single one. Frontend handles list rendering.
- `ping_all_connections`: already row-by-row — no change needed beyond iterating across all rows for all users (current behavior).

**Frontend:**
- `GoogleCalendarPanel` becomes a list: one card per connection + "Connect another Google account" button at the bottom. Each card has its own email header, calendar picker (scoped to that connection_id), Save, and Disconnect. The reauth banner needs to identify *which* account expired — banner copy "Reconnect Google Calendar" → "Reconnect alex@work.example.com".
- `useGCalConnection()` returns `GCalConnection[]` instead of single. Or keep single for compatibility and add `useGCalConnections()` plural.
- `useGCalCalendars(connectionId)` becomes scoped per connection.
- Reauth banner on Today: if any connection is `reauth_required`, show banner naming the account. Multiple expired accounts → most-recent-status-flip wins (or stack two banners — design call).

**OAuth state JWT:**
- Add a `connect_intent` claim: `"first" | "additional"`. Callback's upsert uses this to decide INSERT vs UPDATE-by-email. Prevents the swap-by-default bug where re-running OAuth from a UI button silently replaces account A with account B.

**Tests:**
- New: `test_connect_second_account_creates_separate_row`, `test_disconnect_one_account_keeps_others_active`, `test_list_events_fans_out_across_connections`, `test_reauth_banner_names_specific_account`.

**Runbook:**
- Update `deploy/runbooks/gcal-oauth.md` — the smoke-test "Step 1: Connect" becomes "Step 1a: Connect first account" + "Step 1b: Connect second account; verify both appear; verify second connect did NOT overwrite first."

### Out of scope for this item

- Per-account scope variation (e.g., personal account = full readonly, work account = freebusy-only) — defer further. v8.1 grants the same `calendar.readonly` to every account.
- Multi-tenant Jarvis (separate users on the same backend) — this is still single-user; multi-account here means "one Jarvis user has two Google accounts."
- Per-account Fernet key — the global JWT-derived key remains. Adding per-account keying is its own deferred item (CONTEXT D-12 footnote).

### Promotion checklist

- [ ] Phase 8 shipped + verified (single-account flow works end-to-end)
- [ ] Smoke evidence captured proving phase 8 didn't regress
- [ ] Use `superpowers:brainstorming` for Phase 8.1 to lock the multi-account schema design (especially: connection_id backfill strategy, reauth banner UX with multiple expired accounts, OAuth state's `connect_intent` claim)
- [ ] Confirm with user that pings should be per-account (current behavior already supports this — schema change just expands the fan-out surface)

---

## Publish Jarvis Wellbeing extension via GitHub Releases

**Captured:** 2026-05-22
**Source:** User ask during 2026-05-22 session — "publish this extension in chrome extension store so others can use it." Pivoted away from the Web Store after discussing the $5 developer-account fee; user wants a free distribution path for early testers.

### Why GitHub Releases, not the Web Store

- Chrome Web Store charges a one-time $5 developer fee (applies even to "Unlisted" extensions). User explicitly opted out for now.
- Chrome blocks `.crx` sideloads from arbitrary URLs since Chrome 67 — the only realistic free path is a packaged `.zip` that users **Load unpacked** with Developer Mode on. Edge's free store is an option but limits reach to Edge users.
- Decision: publish a built `.zip` via GitHub Releases + bulletproof README install steps. Migrate to Web Store later if the user base justifies the fee.

### Audience

Jarvis users only (hosted `jarvis-assist.help` + self-hosters). Pairing flow stays as-is — no anonymous mode.

### What changes

**Repo / build:**
- `extension/package.json` — add `npm run package` script that runs `npm run build` then zips `extension/dist/` into `jarvis-wellbeing-<version>.zip` at the repo root or `extension/releases/`.
- Bump `manifest.json` version on each release; document the bump rule in the extension README.
- Add icons (16/32/48/128 PNG) under `extension/icons/`. The current manifest has no `icons` block — Chrome shows a default puzzle piece. The icons aren't required for sideload but they make the README screenshots and the toolbar UX look real, and they're prerequisites if we ever publish to a store.

**Release pipeline:**
- GitHub Actions workflow `.github/workflows/release-extension.yml` triggered on tags matching `extension-v*`. Steps: `npm ci` in `extension/`, `npm run build`, zip `dist/`, `softprops/action-gh-release` to upload the `.zip` as a release asset. No secrets needed — public asset.
- Release notes template lives in `extension/RELEASE_NOTES_TEMPLATE.md`; CI fills version + date.

**Privacy policy (Chrome Web Store still expects this even for sideload-distribution if we ever migrate):**
- Add `/privacy` route to the Jarvis frontend (`frontend/src/pages/Privacy.tsx`). Static markdown rendered via existing prose styles. Content covers: what's tracked (allowlist domains only, domain + page title), what isn't (paths, query strings, content), incognito exclusion, opt-out (popup disconnect + server-side device revoke), data retention.
- Link from the extension README, the popup footer, and the in-Jarvis Settings → Browser Extension panel.

**In-Jarvis install page (optional but high-leverage):**
- Add `/extension` route or a tab inside Settings → Browser Extension. Buttons: "Download for Chrome (.zip)" → fetches latest GitHub Release asset; "Installation guide" → step-by-step screenshots of `chrome://extensions` → Developer Mode → Load unpacked. Eliminates the most fragile step in onboarding.

**Extension README rewrite:**
- Move "Build + sideload" to a "For developers" section. Lead with the user-facing path: download .zip → unzip → load unpacked → pair with Jarvis. Include the "Disable developer mode extensions" warning Chrome shows on launch and explain it's safe to dismiss.
- Add screenshots of the install flow (capture once, store under `extension/docs/install/`).

**Versioning + update path:**
- No auto-update for sideloaded extensions. Document this. Either: (a) the popup pings GitHub Releases on startup and shows a banner when a newer version exists, with a "Download update" link; or (b) leave update discovery passive and rely on README. Recommend (a) — small content script change, big retention win.

### Out of scope for this item

- Microsoft Edge Add-ons listing (free, but separate listing prep + assets — a follow-up if Edge users complain).
- Chrome Web Store submission (the $5 fee + listing assets — separate item if/when justified).
- Firefox port (manifest V2 vs V3 differences, AMO submission flow — entirely separate effort).
- Web Store privacy review questionnaire — only relevant when we actually submit.

### Promotion checklist

- [ ] Confirm `/privacy` page copy with user (probably wants to read it first before it goes live on jarvis-assist.help)
- [ ] Decide on the popup auto-update-check (recommended) vs README-only
- [ ] Allocate icon design (commission, AI-generate, or reuse the existing Jarvis brand asset)
- [ ] Use `superpowers:brainstorming` for the new phase to lock: release-asset naming, version-bump policy, in-Jarvis install page scope
- [ ] Verify the GitHub Releases asset can be downloaded by an unauthenticated user (public repo or release made public)
