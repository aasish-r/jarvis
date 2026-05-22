# Mobile Digital Wellbeing — Android via Automate — Design Spec

> Extends the existing Chrome-extension wellbeing pipeline so an Android phone can stream per-app foreground/background usage events to Jarvis through an Automate flow, paired through the existing device flow.

## Overview

The wellbeing v1–v3 milestones shipped a Chrome extension that streams browser engagement events into a `wellbeing` domain, with a Today rail widget. The same data model, ingest endpoint, rollup engine, and `summary()` boundary already exist. This spec adds **Android as a second device kind on the same pipeline**.

The capture client is **Automate (LlamaLab)** — a free Play-Store automation app that reads `UsageStatsManager` events and POSTs them to `/api/wellbeing/events`. No custom Android app is built. A custom Android app is anticipated as a future broader initiative (today screen, home-screen widgets, push); when that ships, it absorbs this feature without server changes.

**Core value:** When the user's phone has been the source of distraction (Instagram, TikTok, Reddit), Jarvis sees it and the rail widget / journal enrichment / AI grounding all light up automatically. The same surface that explains "you opened X 14× during your 9–11 focus block" now also explains the equivalent on phone.

## Decisions

| Topic | Decision |
|---|---|
| Capture client | **Automate** (free tier, free or $7 one-time premium). Custom Android app deferred to a separate broader initiative. |
| Platform scope | **Android only.** iOS off the table for this spec. |
| Fidelity | **Per-app foreground events** (not daily totals). Mirrors browser pipeline; reuses rollup engine. |
| Pairing | **Existing 6-digit code flow.** Phone is just another `wellbeing_devices` row. |
| Ingest endpoint | **Existing `POST /api/wellbeing/events`, extended.** No new endpoint. |
| Storage | **Same `wellbeing_*` tables.** Two new nullable columns: `platform`, `app_package`. `domain` becomes nullable. `wellbeing_tracked_domains` gets `kind` and `app_package`. |
| Allowlist filtering | **Server-side.** Automate doesn't have block budget to filter; server is single source of truth. Toggles take effect immediately. |
| Cross-platform aggregation ("Instagram total" across web + phone) | **Deferred to V2.** V1 displays them as separate rows. Schema is ready; canonical-app table not built yet. |
| Rollup computation | **Synchronous, idempotent recompute.** Same as browser. |
| Privacy posture | Domain/package only. **No in-app screen titles, no notification bodies, no incognito-equivalent.** Allowlist-gated. |
| Distribution | **`.flo` file committed to repo + setup runbook.** Single user today; multi-user distribution would require per-user Automate setup, accepted as friction. |

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Android phone                                              │
│                                                             │
│   Automate flow (≤30 blocks, free tier)                     │
│   ├─ Periodic alarm (every 15 min)                          │
│   ├─ Read last_flush_ts from Automate variable store        │
│   ├─ App-statistics block: events since last_flush_ts       │
│   ├─ Build JSON {events: [...]}                             │
│   ├─ HTTP POST  →  /api/wellbeing/events                    │
│   │   Authorization: Bearer <pasted-once at setup>          │
│   └─ On 2xx: save now() as new last_flush_ts                │
│                                                             │
│   Permissions granted once:                                 │
│   ├─ Usage data access  → enables UsageStatsManager         │
│   └─ Battery-opt whitelist for Automate                     │
└─────────────────────────────────────────────────────────────┘
                           ↓ HTTPS
┌─────────────────────────────────────────────────────────────┐
│  Jarvis FastAPI (no new endpoint)                           │
│                                                             │
│   POST /api/wellbeing/events    (existing, EXTENDED)        │
│   ├─ accepts new event_types: app_focused, app_blurred      │
│   ├─ accepts platform="android"                             │
│   └─ accepts app_package="com.instagram.android"            │
│                                                             │
│   wellbeing_events  (existing, two new nullable cols)       │
│   wellbeing_daily_rollups  (existing, +platform, +pkg)      │
│   wellbeing_tracked_domains  (existing, +kind, +pkg)        │
│                                                             │
│   summary()  (existing, contract unchanged)                 │
└─────────────────────────────────────────────────────────────┘
                           ↓
       Existing surfaces light up automatically:
       ├─ Today rail widget shows app distractions too
       ├─ Settings page lists Android device alongside browser
       └─ Future AI grounding gets phone+web together
```

### Why this shape

1. **Mobile is just another device.** No "mobile" service, no "app domain." Same `wellbeing_*` tables, same ingest endpoint, same rollup engine. The HTTP contract is the only boundary that matters; Automate today, Kotlin app tomorrow, both clients of the same shape.
2. **Automate is one client of many.** When the future Android app ships, it sends the same payload to the same endpoint with the same auth. No server change.
3. **Reuse `summary()` end to end.** Every existing consumer (rail widget, journal, future AI grounding) reads through `summary()`; mobile data flows through it without surface code changes.

## Data Model

### `wellbeing_events` — additions

| Column | Type | Notes |
|---|---|---|
| `platform` | `String(16)` nullable | `'web'` or `'android'`. Migration backfills existing rows to `'web'`. |
| `app_package` | `String(255)` nullable | Android package name; null for web. |
| `domain` | `String(255)` **nullable** (was non-null) | Set for web rows; null for Android. |

**Application-level invariant** (enforced in `schemas.py`): exactly one of `(domain, app_package)` is set per row. We do not enforce at DB level — SQLite check constraints are a footgun across migrations.

New `event_type` values:

- `app_focused` — Android `MOVE_TO_FOREGROUND` event.
- `app_blurred` — Android `MOVE_TO_BACKGROUND` event.

Browser keeps `tab_focused` / `tab_blurred`. Distinct strings make filtering by source cheap.

New index: `(user_id, app_package, occurred_at)` — mirrors the existing `(user_id, domain, occurred_at)`.

### `wellbeing_daily_rollups` — additions

| Column | Type | Notes |
|---|---|---|
| `platform` | `String(16)` nullable | `'web'` or `'android'`. |
| `app_package` | `String(255)` nullable | Same nullable rule as events. |

Unique index changes from `(user_id, date, domain)` to `(user_id, date, platform, COALESCE(domain, app_package))`. SQLite supports expression indexes (3.9+); we're well above that in dev and prod.

`category` stays a string (`social` / `entertainment` / `news` / `focus` / `other`).

### `wellbeing_tracked_domains` — additions

| Column | Type | Notes |
|---|---|---|
| `kind` | `String(16)` not null default `'web'` | `'web'` or `'android'`. |
| `app_package` | `String(255)` nullable | Set for `kind='android'`; null for `kind='web'`. |

Unique index becomes `(user_id, kind, COALESCE(domain, app_package))`.

User-facing concept stays "tracked items"; UI labels by `kind`.

#### Default Android seed (upserted on first Android-device pairing)

```
com.instagram.android       social
com.zhiliaoapp.musically    entertainment    (TikTok)
com.google.android.youtube  entertainment
com.twitter.android         social
com.reddit.frontpage        social
com.facebook.katana         social
com.snapchat.android        social
com.linkedin.android        social
com.netflix.mediaclient     entertainment
com.amazon.kindle           focus
com.spotify.music           other
```

Plus the same toggle UX as the web allowlist. Seed is editable; user can add or remove.

### `wellbeing_devices` — no change

`name` already accepts arbitrary strings ("Pixel 8 — Automate"). `token_hash` works the same. We deliberately do **not** add a `kind` column; device kind is implied by what events arrive on its token. Keeps the table dumb.

### Migration

One Alembic migration. Each `op.batch_alter_table` block uses `recreate='always'` to avoid SQLite NULL-default bugs that bit phase 5.

```
alembic revision -m "wellbeing: android device support"
```

Operations:

1. `wellbeing_events`: add `platform` (nullable, default `'web'` for backfill, then drop default), add `app_package` (nullable), make `domain` nullable, drop+recreate the existing `(user_id, domain, occurred_at)` index, add `(user_id, app_package, occurred_at)` index.
2. `wellbeing_daily_rollups`: add `platform` (nullable), add `app_package` (nullable), drop `(user_id, date, domain)` unique index, recreate as `(user_id, date, platform, COALESCE(domain, app_package))`.
3. `wellbeing_tracked_domains`: add `kind` (non-null default `'web'`), add `app_package` (nullable), drop `(user_id, domain)` unique index, recreate as `(user_id, kind, COALESCE(domain, app_package))`.

## HTTP Contract

### Endpoint (extended, not new)

```
POST /api/wellbeing/events
Authorization: Bearer <device-token>
Content-Type: application/json
```

### Request body

```json
{
  "platform": "android",
  "events": [
    {
      "event_type": "app_focused",
      "app_package": "com.instagram.android",
      "occurred_at": "2026-05-22T13:42:11Z",
      "data": { "app_label": "Instagram" }
    },
    {
      "event_type": "app_blurred",
      "app_package": "com.instagram.android",
      "occurred_at": "2026-05-22T13:46:33Z"
    }
  ]
}
```

Per-request `platform` field at the top — avoids repeating it on every event. Validated server-side: every event in this batch is treated as that platform. Mixed-platform batches are rejected (422).

### Per-event fields

| Field | Required | Notes |
|---|---|---|
| `event_type` | yes | `app_focused` or `app_blurred` for Android. |
| `app_package` | yes for Android | Must match `^[a-zA-Z][a-zA-Z0-9_.]+$`, max 255. |
| `occurred_at` | yes | ISO 8601, UTC, `Z`-suffixed. Server records `ingested_at` separately. |
| `data` | optional | JSON. Server reserves `app_label` (display name). Future fields: `notification_count`, `screen_state`. |
| `domain` | omitted for Android | If sent for an Android batch, 422. |
| `title` | omitted for Android | Privacy-by-default. We don't capture in-app screen titles. |

### Response

```json
{ "accepted": 142, "skipped": 8 }
```

`skipped` reasons (logged internally but not enumerated in the response, to avoid leaking allowlist state to a paired-but-revoked client): package not in allowlist, `enabled=false`, batch idempotency dedup.

### Status codes

- `202 Accepted` — normal path. Used (not 200) because rollup computation can be deferred.
- `400` — malformed JSON, bad event_type, mixed platforms.
- `401` — invalid/expired/revoked device token. Automate flow surfaces this as a Toast: "Reconnect Jarvis to Android."
- `413` — payload too big. Hard cap of **1000 events / 256 KB per request**. Client paginates.
- `422` — schema validation failed (e.g., `domain` provided on android batch).
- `429` — rate limit. **6 req/min/device**, generous since normal cadence is 1 req per 15 min.

### Idempotency

Natural key: `(device_id, event_type, app_package, occurred_at)`. Inserts use `INSERT ... ON CONFLICT DO NOTHING` on this composite. Real Android usage events have unique `(package, occurred_at)` per device — `MOVE_TO_FOREGROUND` events are intrinsically time-ordered and non-repeating — so a natural key is sufficient. Clients do not need to send UUIDs.

### Pagination behavior on the client

If `last_flush_ts` is days ago because the phone was offline:

1. Automate queries `UsageStatsManager` for events since `last_flush_ts`.
2. Could be thousands of events; flow chunks into 1000-event batches.
3. POSTs each batch sequentially.
4. Updates `last_flush_ts` to the batch's last `occurred_at` **only on 2xx**.
5. If batch 3 of 5 fails, the next run picks up from the start of batch 3.

This is what makes the "save on 2xx" rule work — partial progress is preserved.

### Server-side allowlist filtering

When events arrive, the server filters against `wellbeing_tracked_domains` for that user where `kind='android'` and `enabled=true`. Events for non-allowlisted packages are dropped with a `skipped` increment. **The client does not need a copy of the allowlist** — Automate doesn't have the block budget.

This differs from the Chrome extension (which filters client-side). We accept the bandwidth cost (~50 events/day for a heavy user; trivial) in exchange for a flow that fits the free tier. Side benefit: toggles in Settings have **immediate effect** with no client poll cycle.

### `data.app_label`

Automate may send Android's display name (e.g. "Instagram") in `data.app_label` if its App-Statistics block exposes it. If only `packageName` is available, the field is omitted. Server stores `app_label` in `wellbeing_events.data` JSON when present; rollup carries it forward to `wellbeing_daily_rollups` if not already set, so UI can show friendly names without a second lookup. **Fallback chain in UI:** `app_label` → cached `wellbeing_app_labels` lookup (V2, if needed) → `app_package`. V1 is acceptable showing raw package names; pretty names are a nice-to-have.

## Automate flow

### Persistent state (Automate global variables)

- `JARVIS_BASE_URL` — `https://jarvis-assist.help` (production). Editable in flow before paste.
- `JARVIS_DEVICE_TOKEN` — long-lived bearer, pasted at pairing time.
- `LAST_FLUSH_TS_MS` — epoch milliseconds. Initialized to `now() - 1 day` on first run so we don't re-ingest historical events.
- `LAST_HTTP_STATUS` — for diagnostics; surfaced in a separate optional status flow.

### The flow, block by block (14 blocks; ≤30-block free tier cap)

```
1.  [Trigger: Time]
        Fires every 15 minutes (cron-style: every :00, :15, :30, :45)
        ↓
2.  [Variable get: LAST_FLUSH_TS_MS]
        ↓
3.  [Date set: now_ts_ms = System.currentTimeMillis()]
        ↓
4.  [App statistics: events between LAST_FLUSH_TS_MS and now_ts_ms]
        Returns array of {packageName, eventType, timestampMs}
        Filters to MOVE_TO_FOREGROUND (1) and MOVE_TO_BACKGROUND (2)
        ↓
5.  [Expression: if events.length == 0 → goto 14 (skip POST)]
        ↓
6.  [Expression: build events_json from events array]
        Map MOVE_TO_FOREGROUND → "app_focused"
        Map MOVE_TO_BACKGROUND → "app_blurred"
        Format occurred_at as ISO 8601 UTC
        ↓
7.  [Expression: build payload_json
        = {"platform": "android", "events": events_json}]
        ↓
8.  [HTTP request: POST {JARVIS_BASE_URL}/api/wellbeing/events
        Headers:
          Authorization: Bearer {JARVIS_DEVICE_TOKEN}
          Content-Type: application/json
        Body: payload_json
        Timeout: 30s ]
        ↓
9.  [Expression: response_code]
        ↓
10. [If response_code == 202 → goto 11]
    [If response_code == 401 → goto 13 (toast + flow ends, do NOT update LAST_FLUSH_TS)]
    [Else                    → goto 14 (flow ends, do NOT update LAST_FLUSH_TS)]
        ↓
11. [Variable set: LAST_FLUSH_TS_MS = now_ts_ms]
        ↓
12. [Variable set: LAST_HTTP_STATUS = "ok"]
        → goto 14 (end)
        ↓
13. [Toast: "Jarvis: device unlinked. Re-pair in Settings."]
    [Variable set: LAST_HTTP_STATUS = "auth_failed"]
        ↓
14. [Flow end]
```

Block budget: **14 used / 30 free-tier cap**. Headroom for:

- "Force flush now" trigger (manual button via shortcut). +2 blocks.
- Pagination loop for catch-up after offline periods. +5 blocks.
- "First-of-day" status notification ("synced 142 events"). +3 blocks.

All three together: 24 blocks, still under cap.

### What Automate's "App statistics" block actually returns

**This is the highest-impact open question and must be verified in plan-phase research before Wave 3 starts.** Two outcomes:

- **If the block returns events** (foreground/background timestamps with package names): the design above is correct. ~1 day of flow work in Wave 3.
- **If the block returns daily totals only** (per-app minutes-used per day): we restructure to send daily totals via a parallel `wellbeing_daily_totals` ingest path. The schema and rollup logic still work — totals become a single rollup row per day. Adds ~0.5 day of server work; subtracts ~0.5 day of flow work.

Verification step at plan-phase: install Automate on the test device, build a 3-block test flow, log the block's output, file finding into the plan.

### Setup runbook (8 steps, ~3–4 minutes for someone who's never used Automate)

1. Install Automate from Play Store. *(30 sec)*
2. Settings → Apps → Special access → **Usage data access** → toggle Automate on. *(60 sec — gnarliest step, scary OS warning)*
3. Settings → Apps → Automate → Battery → **Unrestricted**. *(30 sec)*
4. Jarvis Settings → **Connect Android phone** → tap "Generate code". *(15 sec)*
5. Tap the .flo download link in Jarvis to open the file in Automate. *(15 sec — flow imports automatically)*
6. In Automate, open the imported flow → edit the `JARVIS_DEVICE_TOKEN` block → paste the code. *(30 sec)*
7. Tap Start (▶). *(5 sec)*
8. Back in Jarvis, confirm the device shows up in the Settings devices list with "Last seen" updating. *(15 sec)*

The two friction points (steps 2 and 3) are Android-OS friction, not Automate-friction. Any solution — including a custom Jarvis Android app — would face the same Usage Access permission dialog.

### Distribution of the `.flo` file

- Binary `.flo` committed at `mobile/jarvis-android-wellbeing.flo` (Automate's proprietary format).
- Markdown source-of-truth at `mobile/flow-description.md` documenting every block; lets us regenerate the flow if the format changes.
- Setup runbook at `mobile/android-automate-setup.md` with screenshots.
- Jarvis Settings UI exposes a download link to the `.flo` file; user clicks it from their phone's browser; Android offers to open in Automate.

### Reliability behaviors

| Failure mode | Behavior |
|---|---|
| Phone offline | Next run reads events since `LAST_FLUSH_TS_MS` (unchanged), catches up. Zero loss. |
| Server 5xx | LAST_FLUSH_TS_MS not updated; next run retries same window. Idempotent on server. |
| Token revoked | Toast on screen; LAST_HTTP_STATUS = `auth_failed`. User re-pairs and updates the flow variable. |
| Phone reboots / Automate killed by OS | Flow resumes on next 15-min alarm; LAST_FLUSH_TS_MS persists in Automate's variable store. |
| User disables battery whitelist | Alarm interval slips to 30–60 min on aggressive OEMs. Late arrival OK. |
| User reinstalls Automate | LAST_FLUSH_TS_MS lost; new flow re-initializes to `now - 1 day`. We accept losing >24h history on reinstall (rare). |

### Privacy in the flow

The flow reads `packageName` only — never reads in-app screen contents, page titles, notification bodies, or anything inside individual apps. UsageStatsManager doesn't *expose* that data; even a buggy flow couldn't accidentally leak it. The only network request the flow makes is to `JARVIS_BASE_URL` — no third-party hosts.

## Rollups, classifier, surfaces

### Rollup computation (synchronous, idempotent, mirrors browser pipeline)

Rollup engine keys on `(user_id, date, platform, COALESCE(domain, app_package))`.

**Sessionization for Android.** Android gives us paired events: every `MOVE_TO_FOREGROUND` is followed by exactly one `MOVE_TO_BACKGROUND` (or end-of-day, if the user goes to sleep mid-app). The rollup engine pairs them per-package per-day:

```python
def session_duration(events_for_pkg_today):
    duration = 0
    open_at = None
    for e in sorted(events_for_pkg_today, key=lambda x: x.occurred_at):
        if e.event_type == "app_focused":
            open_at = e.occurred_at
        elif e.event_type == "app_blurred" and open_at:
            duration += (e.occurred_at - open_at).total_seconds()
            open_at = None
    # dangling open at end-of-day → cap at midnight
    if open_at:
        duration += (end_of_day - open_at).total_seconds()
    return duration
```

`opens_count` = count of `app_focused` events for that (date, package). `scroll_burst_count` = 0 for Android in V1 (we don't capture scroll bursts on phone).

**Out-of-order / late-arriving events.** Every ingest invalidates the rollup row for any `(user_id, date, package)` it touches and recomputes from `wellbeing_events` for that day. Cost: SELECT + DELETE + INSERT per affected (date, package), bounded by batch size. Trivial at 100 events/day.

### Classifier

Add `ANDROID_PACKAGE_CATEGORIES` dict to `wellbeing/classifier.py`:

```python
ANDROID_PACKAGE_CATEGORIES = {
    "com.instagram.android":      "social",
    "com.zhiliaoapp.musically":   "entertainment",   # TikTok
    "com.google.android.youtube": "entertainment",
    "com.twitter.android":        "social",
    "com.reddit.frontpage":       "social",
    "com.facebook.katana":        "social",
    "com.snapchat.android":       "social",
    "com.linkedin.android":       "social",
    "com.netflix.mediaclient":    "entertainment",
    "com.amazon.kindle":          "focus",
    "com.spotify.music":          "other",
    # ~20 more — top-30 attention-relevant apps.
}

def classify(*, domain: str | None, app_package: str | None) -> str:
    if app_package:
        return ANDROID_PACKAGE_CATEGORIES.get(app_package, "other")
    if domain:
        return DOMAIN_CATEGORIES.get(domain, "other")
    return "other"
```

User overrides via `wellbeing_tracked_domains.category` work identically for both kinds.

### Surfaces — what lights up automatically

Every existing surface reads through `summary()`, and `summary()` returns rollups regardless of platform. **Mobile data appears everywhere browser data appears with zero per-surface code changes.**

- **Today rail widget** — already shipped. Includes Android apps automatically.
- **Mental dashboard tile** — planned for V2; will pick up Android automatically.
- **Journal enrichment** — V3; same.
- **AI extraction grounding** — V3; same.

UI changes in the *Settings* surface only:

- **"Connect Android phone" panel** added beside "Connect Browser." Same visual idiom as the Telegram-link panel. Generates code, shows .flo download link, lists paired Android devices (each with last-seen time and revoke button).
- **Tracked-items list** gets a `kind` badge. Web rows show `[Web]`, Android rows show `[Android]`. Section header groups them.

We do **not** add a separate "mobile" tab. Mobile is just a third device kind in the existing UI.

### Audit trail

Every Android ingest writes one `ai_audit_logs` row with `action_type='wellbeing_ingest_android'`, `summary='accepted N, skipped M'`, `metadata={device_id, batch_size, time_range}`. Mirrors the browser ingest's existing audit pattern.

## Phasing

One cohesive ship — no V2/V3 split inside the *mobile* feature itself, because the surfaces it lights up are already V1.

### Wave 1 — server schema + ingest (~1 day, server-only)

- Alembic migration: add columns, drop/recreate indexes, backfill `kind='web'` and `platform='web'`.
- `schemas.py`: extend ingest payload to accept `platform: Literal["web", "android"]` and `app_package`. Validate exactly-one-of `(domain, app_package)` per event.
- `ingest.py`: route Android batches through the same `accept_events` function with new event-type strings.
- `classifier.py`: add `ANDROID_PACKAGE_CATEGORIES` dict, update `classify()` signature.
- `rollups.py`: extend rollup key to `(user_id, date, platform, key)`.
- Tests: ingest accepts/rejects expected payloads; rollup correctness for paired focus/blur events; idempotency on retry; allowlist filter respects `kind`.
- `summary()`: no contract change; verify it surfaces Android rows.

### Wave 2 — Settings UI (~0.5 day, paper.design tokens, reuse Telegram-link panel idiom)

- "Connect Android phone" panel mirroring "Connect Browser." Generates pairing code, shows `.flo` download link, lists devices.
- Tracked-items list: add `kind` badge and grouping.
- Frontend tests for the new panel.

### Wave 3 — Automate flow (~1 day, mostly on-device iteration)

- **First**: verify what Automate's App-Statistics block actually returns (events vs daily totals). Outcome shapes the rest of this wave.
- Build the 14-block flow on a phone.
- Test happy path, network failures, token revocation, large catch-up windows.
- Export `.flo` to repo at `mobile/jarvis-android-wellbeing.flo`.
- Write `mobile/flow-description.md` (markdown source of truth).
- Write `mobile/android-automate-setup.md` setup runbook with screenshots.

### Wave 4 — End-to-end smoke + doc polish (~0.5 day)

- Pair phone, leave it for a day, verify rail widget shows Android data.
- Confirm idempotency on a forced re-flush.
- Tighten setup docs based on what was confusing during real setup.
- Optional: short Loom-style video embedded in setup doc.

**Total: ~3 days realistic.**

## Open Questions (deferred to plan-phase)

1. **Battery-opt UX.** Some OEMs (Samsung, Xiaomi) hide battery whitelist deeper and re-enable optimization after updates. Worth adding a "test sync" button in Jarvis Settings that pings the device and warns if it's silent for >30 min? Defer.
2. **Cross-platform aggregation timing.** Build the canonical-app mapping in V2 trigger-driven (when the rail widget gets crowded), or never? Defer.
3. **Catch-up pagination loop.** Listed as +5 blocks, optional in V1. If 24h-offline catches up cleanly without it (UsageStatsManager returns ~2k events for a heavy user-day), drop it. Verify during Wave 3.
4. **Foreground-service workaround for aggressive OEMs.** If Pixel and Samsung behave acceptably, no workaround needed. If not, the workaround is "Automate's persistent notification mode" — costs the user a permanent low-priority notification. Defer based on real-world observation.
5. **What does Automate's App-Statistics block actually return?** Verified in plan-phase before Wave 3 starts. **Highest-impact unknown.**

## Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Automate's App-Statistics block returns daily totals instead of events | Verified in plan-phase research before starting work; if true, restructure to send daily totals via a `wellbeing_daily_totals` ingest path. Schema and rollup still work. |
| Aggressive OEM kills Automate flows entirely | Detection: `last_seen_at` doesn't update for >2h. Surface in Settings as a warning. Mitigation: foreground-service mode in Automate (paid feature). |
| Free-tier 30-block cap insufficient once we add catch-up + status flow | Stay under cap (lean implementation), or user buys $7 lifetime unlock. Document both. |
| User accidentally allows incognito-equivalent Android apps onto allowlist | UX: confirmation modal when adding any package starting with `com.android.chrome` or `*.incognito.*`. Defer to plan-phase. |
| `app_package` collision with web `domain` | Schema separation: `domain` and `app_package` are distinct columns. The `(platform, key)` rollup key keeps them apart. |
| Server-side allowlist filtering means a misconfigured allowlist drops everything silently | Toast on the phone (`"Synced 0 events; check allowlist"`) when accepted=0 for >2 consecutive flushes. +2 blocks. |
| Late events from a long-offline phone overwrite a recent rollup | Rollup recompute is idempotent — recomputes from raw events for any touched `(date, package)`. Late events are absorbed correctly. |
| Multi-user distribution friction (every user must install Automate, grant permissions, optionally pay $7) | Acknowledged: this is a single-user-today design. Multi-user distribution is the trigger for graduating to a custom Jarvis Android app, where wellbeing capture becomes a 200-line feature. Server contract stays. |

## Non-Goals (V1)

- iOS support. Off the table.
- Per-app screen titles or in-app screen names. Privacy-by-default.
- Notification volume tracking. Future signal once we have reason.
- Site/app blocking on phone. Different feature with different threat model.
- Cross-platform aggregation ("Instagram total"). V2.
- A custom Jarvis Android app. Separate larger initiative; absorbs this feature later.
- Apple Watch / wearable data. Off the table.

## Design Language

UI surfaces inside Jarvis (Settings panel for Android-device pairing, tracked-items list updates) MUST conform to the design language in **paper.design** — Jarvis's source-of-truth design file accessed via the Paper MCP. The implementing phase MUST:

1. Open paper.design via MCP and confirm tokens before writing UI code.
2. Reuse existing Jarvis component primitives (cards, list rows, settings groups). Reuse the Telegram-link panel as the closest analog.
3. Run UI smoke against paper.design references before marking the phase complete.

The `.flo` file's UI lives inside Automate (third-party app); not in scope for paper.design.

## References

- Existing browser pipeline spec: `docs/superpowers/specs/2026-05-20-digital-wellbeing-design.md`.
- Existing browser implementation plan: `docs/superpowers/plans/2026-05-21-digital-wellbeing-v2-v3-build.md`.
- Telegram bot (closest pattern for opt-in connector + linking): `docs/superpowers/specs/2026-05-11-telegram-bot-design.md`.
- Android `UsageStatsManager` API reference (cited in the Automate flow doc).
- Automate documentation home: `https://llamalab.com/automate/doc/` (specific pages cited in plan-phase research).
- ExtractionEngine grounding pattern: `backend/app/ai/extraction.py` (late-binding cross-domain reads — applies once V3 grounding lights up Android data).
