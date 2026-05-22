---
phase: 08-google-calendar-oauth-read-only
plan: 02
subsystem: frontend
tags: [react, react-query, oauth, google-calendar, ui, settings, today]
requires:
  - 08-01 backend (GET /api/gcal/connection, GET /api/gcal/calendars, PUT /api/gcal/calendars/selection, DELETE /api/gcal/connection, GET /api/gcal/connect)
provides:
  - frontend/src/api/gcal.ts (typed client: getConnection, listCalendars, saveCalendarSelection, disconnectGCal)
  - frontend/src/hooks/useGCalConnection (60s polling, refetchOnWindowFocus, drives banner gating)
  - frontend/src/hooks/useGCalCalendars
  - frontend/src/components/GoogleCalendarPanel (4 states: loading/disconnected/connected/reauth_required)
  - frontend/src/components/GCalReauthBanner (variants: default p-4, inline p-3)
  - frontend/src/components/OAuthCallbackToast (5 reason variants + auto-dismiss)
affects:
  - frontend/src/pages/Settings.tsx (mounts GoogleCalendarPanel + OAuthCallbackToast)
  - frontend/src/pages/Today.tsx (mounts GCalReauthBanner above date label)
tech-stack:
  added: []  # zero new deps — uses existing react-query, react-router-dom, axios, tailwind
  patterns:
    - State-based prev-tracking ("adjust state when prop changes" pattern from
      https://react.dev/learn/you-might-not-need-an-effect) instead of
      useEffect+setState — required by strict react-hooks/set-state-in-effect rule
    - URL-param-derived toast with single-shot latching (snapshot the ?gcal/?reason
      pair, clear from URL, survive re-renders via local state)
    - Local-state-only checkbox toggles with explicit Save batch (deviation from
      WellbeingPanel's per-toggle save — UX rationale documented in UI-SPEC I-02)
key-files:
  created:
    - frontend/src/api/gcal.ts
    - frontend/src/hooks/useGCalConnection.ts
    - frontend/src/hooks/useGCalCalendars.ts
    - frontend/src/components/GoogleCalendarPanel.tsx
    - frontend/src/components/GCalReauthBanner.tsx
    - frontend/src/components/OAuthCallbackToast.tsx
    - frontend/src/__tests__/useGCalConnection.test.tsx (3 tests)
    - frontend/src/__tests__/GCalReauthBanner.test.tsx (6 tests)
    - frontend/src/__tests__/GoogleCalendarPanel.test.tsx (9 tests, covers OAuthCallbackToast too)
  modified:
    - frontend/src/pages/Settings.tsx (3 lines: imports + 2 mounts)
    - frontend/src/pages/Today.tsx (3 lines: import + banner mount + Phase 10 TODO)
decisions:
  - "D-16 (default selection on first connect): handled server-side in Plan 1; UI just renders the server's `selected` flag verbatim."
  - "D-17 (inline panel, not modal): GoogleCalendarPanel mounted as 4th panel after WellbeingPanel via Settings.tsx — no router state, no modal."
  - "D-18 (no first-connect modal): OAuth callback returns to /settings?gcal=connected, OAuthCallbackToast renders the success notice; panel re-renders with calendar picker pre-populated."
  - "D-19 (banner on three surfaces): Today + Settings inline. Planner stub deferred to Phase 10 with explicit TODO comment in Today.tsx."
  - "D-20 (banner copy locked verbatim): heading 'Reconnect Google Calendar', body 'Your authorization expired. Jarvis isn't reading your meetings.', CTA 'Reconnect'. Test 2 of GCalReauthBanner asserts these strings."
  - "D-21 (never silently hide auth failure): banner only renders for status=='reauth_required', no dismiss button, returns null for active/disconnected/revoked. Test 1+5 of GCalReauthBanner verify."
  - "D-24 (Paper MCP UI conformance): orchestrator override applied per UI-SPEC paper_override block (quota exhausted). UI-SPEC verbatim Tailwind classes used as literal source of truth — implementation matches token-for-token."
  - "Strict react-hooks lint: replaced useEffect+setState in GoogleCalendarPanel selection-sync and OAuthCallbackToast latching with the state-based prev-tracking pattern documented at react.dev. Equivalent semantics, lint-clean."
metrics:
  duration_minutes: 8
  completed: 2026-05-22
  tasks_completed: 6
  tests_added: 18
  files_created: 9
  files_modified: 2
---

# Phase 8 Plan 2: Frontend GCal Surface — GoogleCalendarPanel, GCalReauthBanner, OAuthCallbackToast Summary

Lands the entire frontend GCal connect/disconnect/picker/reauth surface — three new components (GoogleCalendarPanel with 4 states, GCalReauthBanner with 2 variants, OAuthCallbackToast with 5 reason variants), two React Query hooks (useGCalConnection with 60s polling, useGCalCalendars), one new typed API module (api/gcal.ts), and minimal mount edits to Settings.tsx + Today.tsx. Zero new dependencies. 18 vitest tests covering all states, all reason mappings, and the D-20 banner copy contract. UI-SPEC followed verbatim per the paper_override block (Paper MCP quota exhausted; visual drift, if any, will surface in /gsd:ui-review later).

## What Was Built

### API Module (Task 1)
`frontend/src/api/gcal.ts` — strict-TS-clean axios wrappers for the four backend endpoints delivered by Plan 1:

- `getConnection()` → `GCalConnection { status, email, connected_at, last_pinged_at }`
- `listCalendars()` → `GCalCalendar[] { id, summary, access_role, is_primary, background_color, selected }`
- `saveCalendarSelection(calendarIds: string[])` → void (PUT /gcal/calendars/selection)
- `disconnectGCal()` → void (DELETE /gcal/connection)

Per UI-SPEC I-01, no `connectStart()` — the Connect button uses `window.location.href = "/api/gcal/connect"` (full-page nav, browser-driven OAuth start).

### React Query Hooks (Task 2 — TDD)
- **`useGCalConnection`**: queryKey `["gcal","connection"]`, `staleTime: 30_000`, `refetchInterval: 60_000`, `refetchOnWindowFocus: true`. The 60s polling is the banner-latency contract: T-08-F4 mitigation per the threat model — banner appears within ~60s of cron flipping the flag (or instantly when user returns to tab).
- **`useGCalCalendars`**: queryKey `["gcal","calendars"]`, `staleTime: 30_000`, `refetchOnWindowFocus: true`, no polling (calendar list only changes on user save).

3 unit tests covering shape, query options, and status surfacing.

### GCalReauthBanner (Task 3 — TDD)
`frontend/src/components/GCalReauthBanner.tsx` — shared banner with two variants:

| Prop | Outer padding | Mount site |
|------|---------------|------------|
| `variant="default"` (or unset) | `p-4` | Today page top of `max-w-[640px]` container |
| `variant="inline"` | `p-3` | Inline at top of GoogleCalendarPanel when `status==reauth_required` |

Both share: `flex items-start gap-4 bg-bg-card border border-border-default border-l-4 border-l-accent-gold rounded-md`, `role="alert"`, `aria-live="polite"`, no dismiss button.

Copy locked verbatim per D-20:
- Heading: "Reconnect Google Calendar"
- Body: "Your authorization expired. Jarvis isn't reading your meetings."
- CTA: "Reconnect"

Returns `null` for any status other than `"reauth_required"` (D-21 invariant; active/disconnected/revoked all render nothing).

6 unit tests covering all 5 status branches, copy, click navigation, and both padding variants.

### GoogleCalendarPanel (Task 4)
`frontend/src/components/GoogleCalendarPanel.tsx` — 4-state Settings panel mirroring WellbeingPanel's structural skeleton (`<section className="border border-border-subtle rounded-lg p-5 mt-6">`):

| State | What renders |
|-------|--------------|
| `isLoading` | `Loading…` text only — no Connect button to avoid flicker (UI-SPEC I-06) |
| `disconnected` / `revoked` | Heading + verbatim description copy + primary CTA `Connect Google Calendar` (becomes `Redirecting…` once clicked) |
| `active` (connected) | Heading + ConnectedHeader (`Connected as {email} · Connected {relative time}`) + h3 `Your calendars` + scrollable `max-h-[280px]` calendar list with checkbox/swatch/name/role-tag rows + Save (disabled until pending changes) + Disconnect |
| `reauth_required` | Inline `<GCalReauthBanner variant="inline" />` + ConnectedHeader + dimmed (`opacity-60 pointer-events-none`) calendar list + disabled Save + enabled Disconnect |

CalendarRow per UI-SPEC I-02: `<label>` with checkbox (`w-4 h-4 cursor-pointer aria-label="Toggle calendar {name}"`), 12px swatch (`w-3 h-3 rounded-sm` with inline `style={{ backgroundColor: cal.background_color }}` — the **only** permitted inline-style use this phase per UI-SPEC color section), truncating name (`text-xs text-text-primary flex-1 truncate`), and right-aligned access-role tag (`text-[10px] uppercase tracking-wide text-text-dim`) — Owner/Writer/Reader/Free-Busy. Primary calendar omits the role tag (implicit per UI-SPEC).

Mutations:
- `saveMut`: invalidates `queryKey: ["gcal"]` on success, fires "Calendar selection saved." toast.
- `disconnectMut`: invalidates `queryKey: ["gcal"]` on success, fires undo toast `"Disconnected from Google."` with inline Reconnect button.

### OAuthCallbackToast (Task 4)
`frontend/src/components/OAuthCallbackToast.tsx` — fixed-positioned (`fixed top-4 right-4 z-50`) toast bound to `useSearchParams()`. Reads `?gcal` + `?reason`, snapshots the pair into latched local state (single-shot per param key), then clears the URL params via `setSearchParams({})` so refresh doesn't re-fire.

Reason mapping per UI-SPEC I-05:

| Trigger URL | Toast role | Copy |
|-------------|------------|------|
| `?gcal=connected` | `status` (polite) | "Connected to Google Calendar." |
| `?gcal=error&reason=user_cancelled` | `alert` (assertive) | "Connect cancelled. You can try again any time." |
| `?gcal=error&reason=exchange_failed` | `alert` | "Couldn't connect to Google. Please try again." |
| `?gcal=error&reason=invalid_state` | `alert` | "Connection request expired. Please try again." |
| `?gcal=error` (any other reason) | `alert` | "Couldn't connect to Google. Please try again." |

Auto-dismiss 4s for success, 8s for error. Click anywhere on toast to dismiss early.

9 unit tests cover all panel states + all 5 reason mappings.

### Page wiring (Task 5)
- `Settings.tsx`: import + mount `<OAuthCallbackToast />` (top of div for predictable effect ordering) and `<GoogleCalendarPanel />` (after `<WellbeingPanel />`). 3 lines added.
- `Today.tsx`: import `<GCalReauthBanner />`, render at top of `max-w-[640px]` container above date label. Banner returns null when status≠reauth_required, so zero visual cost in the common case. Phase 10 TODO comment added for the eventual Planner page mount point (D-19 third surface).

### Lint clean (Task 6)
The strict `react-hooks/set-state-in-effect` and `react-hooks/refs` ESLint rules required two refactors:
- **GoogleCalendarPanel**: replaced `useEffect(() => setPendingSelections(…), [calendars.data])` with the state-based prev-tracking pattern (a `lastSyncedData` state cell driven during render). Identical semantics — pendingSelections resyncs when server data identity changes — but no cascading-render lint violation.
- **OAuthCallbackToast**: replaced `useEffect(() => setToast(resolveToast(…)), [searchParams])` with a derived-snapshot pattern (a `latchedKey` state cell + `toast` state cell, set during render based on the URL params). The auto-dismiss timer + URL-clearing side effects remain in `useEffect` keyed by the latched key — so the toast survives the URL clearing.

Both refactors documented inline with links to react.dev.

## Verification Evidence

| Check | Result |
|-------|--------|
| `npm --prefix frontend run lint` | clean (0 errors) |
| `npm --prefix frontend run typecheck` (`tsc -b` strict) | clean |
| `npm --prefix frontend run test -- --run` | 226 passed (47 files) — 18 new tests across Plan 08-02 |
| `npm --prefix frontend run build` (vite) | success — 736.52 kB JS bundle, 59.68 kB CSS |
| D-20 banner copy verbatim | `grep "Reconnect Google Calendar\|Your authorization expired"` matches GCalReauthBanner.tsx + tests |
| Banner only renders for reauth_required | Tests 1, 5 of GCalReauthBanner.test.tsx assert null for active/disconnected/revoked |
| Inline-style use audit | only one occurrence: `style={{ backgroundColor: cal.background_color || "#e5e7eb" }}` on the 12px swatch (per UI-SPEC color section explicit allowance) |

## Deviations from Plan

**None of substance.** Plan executed task-for-task. Two minor refactors triggered by strict lint (`react-hooks/set-state-in-effect`, `react-hooks/refs`) — these were not specified in the plan but did not change user-visible behavior; documented in commit `cddd47d` and inline component comments.

Test enhancements:
- `GCalReauthBanner.test.tsx`: added a 6th test (variant=default uses p-4) for symmetry — the plan called for 5 tests, the 6th is a one-line counter-check that strengthens the variant contract.
- `GoogleCalendarPanel.test.tsx` Test 2: tightened the email assertion to `getAllByText().length >= 1` because the connected email also appears as the primary calendar's `summary` field (Google's convention). The plan's original phrasing implicitly assumed a single occurrence.

## Threat Model Mitigations

| Threat ID | Disposition | Implementation evidence |
|-----------|-------------|-------------------------|
| T-08-F1 (open-redirect via fake `?gcal=connected`) | accept | Toast is purely visual, no app state mutation. Panel below it always reflects the real `useGCalConnection()` data. |
| T-08-F2 (calendar metadata in cache) | accept | React Query in-memory only; no localStorage/sessionStorage writes for connection state. |
| T-08-F3 (60s polling DoS) | accept | Single-tab single-user. `refetchOnWindowFocus` deduplicates across tabs. |
| T-08-F4 (banner latency on token death) | mitigate | 60s polling + focus-refetch ensures appearance within ~60s of cron flip. |
| T-08-F5 (user dismisses banner unintentionally) | mitigate | Banner has no dismiss button (D-21). It only goes away on actual reconnect or disconnect. |
| T-08-F6 (XSS via calendar.summary) | mitigate | Rendered via JSX text nodes (default escaping); the only inline style uses Google's `backgroundColor` which CSS engine validates. |

## Known Stubs

None. Every component is fully wired to real backend data via React Query hooks. The Phase 10 Planner mount point is documented as a `// TODO` comment in `Today.tsx` only — not a UI stub, but a deferred mount site for a page that doesn't exist yet.

## Self-Check: PASSED

**Files created (verified via `[ -f path ]`):**
- FOUND: frontend/src/api/gcal.ts
- FOUND: frontend/src/hooks/useGCalConnection.ts
- FOUND: frontend/src/hooks/useGCalCalendars.ts
- FOUND: frontend/src/components/GoogleCalendarPanel.tsx
- FOUND: frontend/src/components/GCalReauthBanner.tsx
- FOUND: frontend/src/components/OAuthCallbackToast.tsx
- FOUND: frontend/src/__tests__/useGCalConnection.test.tsx
- FOUND: frontend/src/__tests__/GCalReauthBanner.test.tsx
- FOUND: frontend/src/__tests__/GoogleCalendarPanel.test.tsx

**Commits (per task):**
- c86b3b1 — Task 1: api/gcal.ts
- 0a4501d — Task 2: hooks
- 37b63c7 — Task 3: GCalReauthBanner
- 7ff9995 — Task 4: GoogleCalendarPanel + OAuthCallbackToast
- 706dcf6 — Task 5: page wiring
- cddd47d — Task 6: lint compliance refactors
