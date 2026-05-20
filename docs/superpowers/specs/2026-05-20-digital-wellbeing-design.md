# Digital Wellbeing Tracker — Design Spec

> Optional Chrome extension that streams attention/scrolling-site usage into Jarvis so the user can see how distractions shaped their day and pivot accordingly.

## Overview

Jarvis gains a passive sensor: a Chrome extension the user opts into (like Telegram) that captures engagement events on a curated allowlist of attention-risk sites (X, Reddit, YouTube, Netflix, Instagram, TikTok, etc.). Events flow in batches to a new `wellbeing` domain inside the existing FastAPI backend. Aggregates are surfaced on the mental dashboard, in the companion rail, in night-time journaling, and as grounding context for the AI extraction engine when the user reports a hard day.

**Core value:** When the day didn't go to plan, the user can see *why* — "you opened X 14 times during your 9-11am focus block, total 47 min" — and Jarvis can use that as honest grounding for reflection and mid-day pivots.

## Decisions

| Topic | Decision |
|-------|----------|
| Coupling to Jarvis | Loose / opt-in. Like Telegram: user connects from Settings; without it, Jarvis is unaffected. |
| Architecture | New domain `backend/app/domains/wellbeing/` inside the existing FastAPI app. Same DB. Clean boundaries so future extraction into a separate service is a 1-day refactor. |
| Browser scope | **Chrome only for V1.** Manifest V3. Firefox port deferred until there's a reason to add it. |
| Capture shape | Engagement events: `tab_opened`, `tab_focused`, `tab_blurred`, `scroll_burst`, `idle_30s`, `tab_closed`. Lets us count opens AND time AND scroll bursts. |
| Site scope | User-configurable allowlist with sensible defaults (X, Reddit, YouTube, Netflix, Instagram, TikTok, Twitch, Threads, LinkedIn, Hacker News). Anything not on the list is never reported. |
| Event detail | Domain + page title only. **No URL paths.** Incognito tabs not tracked. |
| Sync model | Buffer in IndexedDB; batch-flush every 15 min (user-configurable via Jarvis settings, propagated to extension via `/config` poll). Immediate flush on tab/browser close. Extension drains queue on startup. |
| Auth | Pairing-code flow (mirrors Telegram). User generates a one-time code in Jarvis Settings, pastes into extension, exchanged for a long-lived per-device bearer token. Each device is named and individually revocable. |
| Aggregation | Backend computes per-day per-domain rollups synchronously inside each ingest request in V1. Async background job deferred to V2 if write latency becomes an issue. Surfaces query rollups, not raw events, by default. |
| Surfaces (V2+) | Mental dashboard tile, companion rail widget, journaling prompt enrichment, AI extraction grounding. All read through one service function `wellbeing.summary(...)`. |
| Design language | All UI surfaces in Jarvis (Settings page for connect/allowlist, dashboard tile, rail widget) MUST follow the design tokens, type scale, spacing, and component idioms in **paper.design** (the Paper MCP source-of-truth). The extension popup itself can use a minimal Tailwind look since it's outside Jarvis's design system, but should not feel jarringly off-brand. |
| Privacy posture | Single-user app, but design assumes browsing data is sensitive: domain-only paths, opt-in allowlist, incognito-blind, per-device tokens revocable from Settings, easy "wipe my wellbeing data" action in V2. |

## Architecture

```
┌───────────────────────────────────────────────────────────────┐
│  Chrome Extension (Manifest V3) — repo path: extension/       │
│                                                               │
│  Background service worker                                    │
│   ├─ chrome.tabs listeners → emit engagement events           │
│   ├─ chrome.alarms (15-min default flush)                     │
│   ├─ IndexedDB queue (survives SW restarts)                   │
│   ├─ chrome.runtime.onSuspend → final flush                   │
│   └─ POST /api/wellbeing/events  (Bearer device-token)        │
│                                                               │
│  Popup UI (minimal)                                           │
│   ├─ Connect to Jarvis (paste pairing code)                   │
│   ├─ Status (connected? last flush? queued count?)            │
│   └─ Disconnect                                               │
│                                                               │
│  Periodic GET /api/wellbeing/config                           │
│   └─ updates allowlist + flush interval                       │
└───────────────────────────────────────────────────────────────┘
                               ↓ HTTPS, JSON
┌───────────────────────────────────────────────────────────────┐
│                       Jarvis FastAPI                          │
├───────────────────────────────────────────────────────────────┤
│                                                               │
│  Auth surfaces                                                │
│   POST /api/wellbeing/link        → generate pairing code     │
│   POST /api/wellbeing/exchange    → code → device token       │
│   GET  /api/wellbeing/devices     → list user's devices       │
│   DELETE /api/wellbeing/devices/{id} → revoke                 │
│                                                               │
│  Extension data plane (device-token auth)                     │
│   POST /api/wellbeing/events      → batch ingest              │
│   GET  /api/wellbeing/config      → allowlist + flush sec     │
│                                                               │
│  Settings UI surfaces (JWT auth)                              │
│   GET  /api/wellbeing/domains     → list tracked domains      │
│   POST /api/wellbeing/domains     → add/remove/toggle         │
│   GET  /api/wellbeing/summary     → for any time range        │
│   POST /api/wellbeing/wipe        → erase all data (V2)       │
│                                                               │
│  domains/wellbeing/                                           │
│   ├─ models.py                                                │
│   │    wellbeing_devices            (linked extensions)       │
│   │    wellbeing_link_tokens        (pairing codes)           │
│   │    wellbeing_events             (raw event stream)        │
│   │    wellbeing_daily_rollups      (per-day per-domain agg)  │
│   │    wellbeing_tracked_domains    (allowlist + category)    │
│   ├─ schemas.py                                               │
│   ├─ service.py                                               │
│   │    summary(user_id, start, end, filters) → SummaryDict   │
│   │    (THE extraction-ready boundary — every surface         │
│   │     reads through this single function)                   │
│   ├─ ingest.py    (batch validation + dedupe + write)         │
│   ├─ rollups.py   (aggregate raw events → daily rollups)      │
│   ├─ classifier.py (default category mapping per domain)      │
│   ├─ linking.py   (pairing-code lifecycle)                    │
│   └─ router.py                                                │
│                                                               │
├───────────────────────────────────────────────────────────────┤
│  Reused: auth/dependencies, settings UI shell, widget         │
│          framework, ExtractionEngine                          │
└───────────────────────────────────────────────────────────────┘
                               ↑ in-process function calls
                               │   (clean extraction boundary)
              ┌────────────────┴────────────────┐
              │  Mental dashboard tile          │ (V2)
              │  Companion rail widget          │ (V2)
              │  Journaling prompt enrichment   │ (V3)
              │  Extraction engine grounding    │ (V3)
              └─────────────────────────────────┘
```

### Why this shape

- **Same FastAPI app, new domain.** Mirrors Telegram (proven pattern in this codebase). Lowest deployment cost. JWT + new device-token path live side by side in `auth/dependencies.py`.
- **Single `summary()` function as the contract** for every consumer. Surfaces never join `wellbeing_*` tables directly. The day blocking lands and we want to extract this into `wellbeing-svc`, that function becomes an HTTP client call and nothing else changes upstream.
- **Raw events + computed rollups.** Raw events are append-only and cheap to write; queries hit aggregate tables. Forensic detail is preserved (we can recompute rollups if categorization changes), and queries stay fast even if event volume grows.

## Data Model

### `wellbeing_devices`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| user_id | FK users | |
| name | string | "Chrome on MacBook" — user-editable |
| token_hash | string | bcrypt of the device bearer token; raw token shown to user once at exchange |
| created_at | datetime | |
| last_seen_at | datetime nullable | updated on each successful ingest |
| revoked_at | datetime nullable | soft-delete; revoked tokens fail auth |

### `wellbeing_link_tokens`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| user_id | FK users | |
| code | string unique indexed | 6-char alphanumeric, displayed in Settings |
| expires_at | datetime | 10 minutes from issue |
| consumed_at | datetime nullable | one-time-use; null until exchanged |

### `wellbeing_events`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| user_id | FK users | |
| device_id | FK wellbeing_devices | |
| event_type | string | `tab_opened` \| `tab_focused` \| `tab_blurred` \| `scroll_burst` \| `idle_30s` \| `tab_closed` |
| domain | string | normalized (no protocol, no www., no path) |
| title | text nullable | page title at event time |
| occurred_at | datetime | event timestamp from extension (UTC) |
| ingested_at | datetime | server receive time (for clock-skew detection) |
| data | JSON nullable | event-type-specific extras (e.g. scroll_burst → `{distance_px: 4200}`) |

Indexes: `(user_id, occurred_at)`, `(user_id, domain, occurred_at)`.

### `wellbeing_daily_rollups`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| user_id | FK users | |
| date | date | local day for the user |
| domain | string | |
| category | string | from classifier (focus / social / entertainment / news / other) |
| opens_count | int | distinct `tab_focused` after blur/idle gap |
| active_seconds | int | sum of focused-window time |
| scroll_burst_count | int | |
| first_seen_at | datetime | |
| last_seen_at | datetime | |
| computed_at | datetime | |

Unique constraint: `(user_id, date, domain)`. Recomputed idempotently.

### `wellbeing_tracked_domains`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| user_id | FK users | |
| domain | string | |
| category | string | user override of classifier default |
| enabled | bool default true | toggle without deleting |
| created_at | datetime | |

Default seed on first connect: the 10-domain attention-risk list above.

## API Surface

### Pairing flow (mirrors `telegram_link_tokens`)

```
POST /api/wellbeing/link            (JWT, from Settings UI)
  → 200 { code: "F7K3M9", expires_at: ISO }

POST /api/wellbeing/exchange        (no auth — code IS the auth)
  body: { code, device_name }
  → 200 { device_id, token: "..." }   (token shown ONCE)
  → 410 if expired/consumed
```

### Ingest plane (device-token auth)

```
POST /api/wellbeing/events
  Authorization: Bearer <device-token>
  body: { events: [ { event_type, domain, title?, occurred_at, data? }, ... ] }
  → 202 { accepted: N, skipped: M }   (skipped = not on allowlist or invalid)

GET /api/wellbeing/config
  Authorization: Bearer <device-token>
  → 200 {
      tracked_domains: ["x.com", "reddit.com", ...],
      flush_interval_seconds: 900,
      capture_titles: true,
      capture_incognito: false
    }
```

### Settings + surface plane (JWT auth)

V1 endpoints:

```
GET    /api/wellbeing/domains            → list
POST   /api/wellbeing/domains            → upsert one (domain, category, enabled)
DELETE /api/wellbeing/domains/{domain}

GET    /api/wellbeing/devices            → list
DELETE /api/wellbeing/devices/{id}       → revoke

GET    /api/wellbeing/summary
  query: start_date, end_date, focus_blocks?, group_by? (domain|category|hour)
  → 200 SummaryDict
```

Deferred to V2:

```
POST   /api/wellbeing/wipe               → 204, deletes all events/rollups/devices for user
```

### `summary()` shape (the extraction-ready boundary)

```python
class SummaryDict(TypedDict):
    range: { start: date, end: date }
    totals: { active_seconds: int, opens: int, scroll_bursts: int }
    by_domain: list[{ domain, category, active_seconds, opens, scroll_bursts }]
    by_category: list[{ category, active_seconds, opens }]
    by_hour: list[{ hour: int, active_seconds: int }]   # 0-23, user local
    top_distractions: list[{ domain, active_seconds, top_titles: list[str] }]
    focus_block_compliance: list[{                      # if blocks passed
        block_start, block_end,
        distraction_seconds, opens_during_block, top_domain
    }]
```

Every V2/V3 surface is a thin caller of this function with different params.

## Extension (Chrome Manifest V3)

### Repo location

```
extension/
  manifest.json           (MV3, minimum permissions: tabs, storage, alarms, scripting)
  background.ts           (service worker — listeners, queue, flush)
  popup.html / popup.tsx  (connect / status / disconnect)
  options.html (V2)
  src/
    api.ts                (fetch wrapper for Jarvis)
    queue.ts              (IndexedDB queue ops)
    classifier.ts         (allowlist matching)
    storage.ts            (chrome.storage.local typed wrappers)
  package.json
  vite.config.ts          (single-file build with @crxjs/vite-plugin)
```

### Permissions (minimum-viable)

- `tabs` — read tab URL/title on focus events
- `storage` — config + queue metadata
- `alarms` — scheduled flush
- `host_permissions` — only the user's tracked domains (NOT `<all_urls>`); refreshed when allowlist changes via `chrome.permissions.request` (requires user click)

> **Note on permissions:** dynamic host_permissions require a user click to grant. V1 may simplify by requesting `<all_urls>` once at install; the tradeoff (broader permission ask in Chrome Web Store warning vs. per-domain re-prompts) is decided at the extension implementation phase.

### Event capture rules

- `tab_focused`: emitted when a tab becomes active AND its hostname is on the allowlist.
- `tab_blurred`: emitted when the focused-allowlist tab loses focus (window blur, tab switch, browser close).
- `tab_opened`: emitted on tab create if URL is on allowlist.
- `tab_closed`: emitted on tab close.
- `idle_30s`: emitted via `chrome.idle` API after 30s of no input on an allowlist tab.
- `scroll_burst`: in-page content script (lightweight) tracks scroll deltas; emits one event per ~3-second burst with total distance.

### Privacy posture in extension

- Incognito windows: extension manifest sets `"incognito": "split"`; we do not enable it for incognito by default. (Hard rule in V1 — never expose a setting that even allows incognito tracking.)
- Data never written to `chrome.storage.sync` (would leave the local browser).
- No third-party hosts in `connect-src` CSP — only the configured Jarvis URL.

## Surfacing & UX (V2+, defined for completeness)

| Surface | Phase | Reads from | Notes |
|---------|-------|-----------|-------|
| Mental dashboard tile | V2 | `summary(today)` | Distraction time today, top 3 domains, sparkline by hour. Slots into existing dashboard layout. **Follows paper.design tokens.** |
| Companion rail widget | V2 | `summary(today, focus_blocks=...)` | "You opened X 14× during your 9-11 focus block." Dismissable. Lives in widget registry alongside Open Loops. **paper.design.** |
| Wipe-data action | V2 | n/a | Settings UI button: "Erase all wellbeing data." |
| Journaling prompt enrichment | V3 | `summary(today)` injected into journal prompt | "Today you spent 1h 20m on Reddit. Reflect on it?" |
| AI extraction grounding | V3 | Late-binding import in extraction engine | When user says "today was hard," extractor calls `summary(today)` and adds a system-prompt block: `"User's wellbeing today: ..."`. |
| Site blocking (potential) | V4 | New `wellbeing_blocking_rules` table | Extension polls block rules; intercepts navigation to active-block domains during focus blocks. **This is the most likely trigger to extract wellbeing into a standalone service.** |

## Phasing

### V1 — Pipeline (this milestone)

**Ships:** end-to-end raw data flow with no surfaces beyond Settings.

- New domain `backend/app/domains/wellbeing/`
- Tables: `wellbeing_devices`, `wellbeing_link_tokens`, `wellbeing_events`, `wellbeing_daily_rollups`, `wellbeing_tracked_domains` + Alembic migration
- Endpoints: `link`, `exchange`, `events`, `config`, `domains` CRUD, `devices` list/revoke
- Rollup computation: synchronous after each ingest batch (V1) — async background job deferred to V2 if write latency becomes an issue
- Default classifier: domain → category mapping for the 10 seed sites
- Settings UI: "Connect Browser Extension" panel — generate code, list devices, manage allowlist. **paper.design.**
- Chrome extension: MV3, background SW, popup with connect/status/disconnect, IndexedDB queue, alarmed flush, allowlist-aware capture
- Tests: backend (ingest validation, rollup correctness, auth boundaries); extension (queue persistence, flush retry, allowlist matching)
- Docs: this spec + a brief README in `extension/`

**Doesn't ship in V1:** dashboard tile, rail widget, journal enrichment, AI grounding, blocking, wipe action, options page in extension.

### V2 — Surfaces

- Mental dashboard tile (paper.design)
- Companion rail widget (paper.design)
- Settings: "Wipe wellbeing data" action
- Async rollup background job if needed
- Extension options page (advanced settings: capture titles toggle, custom flush interval override)

### V3 — AI integration

- Journaling prompt enrichment (extraction engine pulls `summary(today)` into night-time journal context)
- AI extraction grounding for "hard day" / "couldn't focus" narratives — late-binding import in extraction engine
- Weekly summary integration (top distractions, week-over-week trend)

### V4 — Blocking & potential extraction

- Site-blocking rules (active during focus blocks)
- At this point, evaluate extraction into `wellbeing-svc` standalone service. The `summary()` function and ingest endpoints become the HTTP boundary; everything else stays as-is.

## Non-Goals (V1)

- Cross-browser support (Firefox, Safari, Arc) — Chrome only.
- Mobile (iOS/Android Safari/Chrome) — desktop only.
- Per-device sync of allowlist via `chrome.storage.sync` — server-side allowlist is the single source of truth.
- Tracking ALL websites — only the user's allowlist.
- Reading URL paths, query strings, page bodies, form contents.
- Tracking incognito tabs.
- Real-time event push (we explicitly chose 15-min batch).
- Dashboard surfaces (V2).
- Site blocking (V4).

## Open Questions (deferred to plan-phase)

1. **Local timezone handling for `wellbeing_daily_rollups.date`.** Jarvis's existing convention should be checked; user_settings may already hold a timezone. If not, V1 uses UTC and revisits.
2. **Title PII risk.** Some titles leak content (Gmail subject lines, Notion page titles). Should the V1 default be "title capture on for the seed-list of pure social/entertainment sites only, off for productivity domains the user adds later"? Defer to plan-phase.
3. **MV3 service-worker lifecycle gotchas.** Chrome aggressively kills idle service workers; the IndexedDB queue plus `chrome.alarms` is the correct pattern, but the 15-min flush window means up to 15 min of events live only in IndexedDB. On laptop sleep that becomes hours. Plan-phase needs to confirm this is acceptable (likely yes — events are timestamped, late-arrival is fine).
4. **Extension build & distribution.** Local sideload only for V1 (developer mode), or publish unlisted to Chrome Web Store? Affects auto-update and signing. Decide at plan-phase.

## Design Language

All Jarvis-side UI surfaces (Settings panel for connect/allowlist/devices, dashboard tile in V2, rail widget in V2) MUST conform to the design language in **paper.design** — Jarvis's source-of-truth design file accessed via the Paper MCP. The implementing phase MUST:

1. Open paper.design via MCP and confirm tokens (color palette, type scale, spacing, component idioms) before writing UI code.
2. Reuse existing Jarvis component primitives where they match (cards, list rows, settings groups). Do NOT introduce new visual patterns.
3. Match the existing Settings page (Telegram-link panel is the closest analog) for consistency.
4. Run UI smoke against paper.design references before marking the phase complete.

The Chrome extension's popup is *outside* this constraint (it lives in browser chrome, not in Jarvis). It should still feel calm and consistent in spirit — minimal Tailwind, no playful affordances — but doesn't need to pixel-match paper.design tokens.

## Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| Extension permissions ask in Chrome Web Store warns user broadly | Start with sideload-only for V1; productize permissions before Web Store submission. |
| MV3 service-worker termination loses queued events | IndexedDB queue (persistent across SW restarts) + flush on `chrome.runtime.onSuspend`. Late-arrival handled via `occurred_at` server-side. |
| Allowlist drift between extension and server | Extension fetches `/config` on every flush; server is the source of truth. |
| Ingest endpoint abuse (forged events) | Device tokens are bound to user; we trust device-asserted timestamps but record `ingested_at` server-side and could add anomaly detection later. |
| Title PII leak if DB is exfiltrated | Domain-only default for V1's seed list is fine; revisit when allowlist expands to productivity domains. |
| Future blocking feature needs sub-100ms response from extension | When V4 lands, evaluate extraction into wellbeing-svc with a thin synchronous block-decision endpoint; the boundary already exists. |

## References

- Telegram bot integration spec: `docs/superpowers/specs/2026-05-11-telegram-bot-design.md` — closest analog for opt-in connector + linking flow.
- Existing widget framework: `backend/app/widgets/` and `frontend/src/widgets/registry.ts` — V2 dashboard tile and rail widget plug into this.
- ExtractionEngine grounding pattern: `backend/app/ai/extraction.py` (late-binding cross-domain reads).
- paper.design — accessed via Paper MCP for design tokens.
