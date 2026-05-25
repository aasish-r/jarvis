# Jarvis Android Wellbeing — Automate Flow Description

## Overview

A 14-block Automate (LlamaLab) flow that periodically collects app usage from Android's UsageStatsManager and POSTs it to the Jarvis wellbeing ingest endpoint.

## Persistent Variables

| Variable | Purpose | Initial Value |
|----------|---------|---------------|
| `JARVIS_BASE_URL` | Server base URL | Set during setup |
| `JARVIS_DEVICE_TOKEN` | Bearer token from pairing | Set during setup |
| `LAST_FLUSH_TS_MS` | Epoch ms of last successful flush | `0` (first run collects 1h) |
| `LAST_HTTP_STATUS` | Last HTTP response code | `0` |

## Block-by-Block

### Block 1: Periodic Trigger
- Type: `Flow beginning` → `Scheduling` trigger
- Interval: 15 minutes
- Network condition: any (will retry on failure)

### Block 2: Check Variables Set
- Type: `Variable value` condition
- If `JARVIS_DEVICE_TOKEN` is empty → Block 14 (Toast "Not configured")
- Else → Block 3

### Block 3: Compute Time Window
- Type: `Variable set`
- `FLUSH_START_MS` = `LAST_FLUSH_TS_MS` (or `now - 3600000` if 0)
- `FLUSH_END_MS` = current epoch ms

### Block 4: App Statistics Query
- Type: `App usage statistics` (requires USAGE_STATS permission)
- Period: from `FLUSH_START_MS` to `FLUSH_END_MS`
- Output: array of usage events

### Block 5: Filter to FOREGROUND/BACKGROUND
- Type: `Expression`
- Filters UsageStats events to type 1 (MOVE_TO_FOREGROUND) and type 2 (MOVE_TO_BACKGROUND)
- Drops system packages (`android.*`, `com.android.*`, launcher, systemui)

### Block 6: Check Events Non-Empty
- Type: `Variable value` condition
- If filtered events are empty → Block 12 (update timestamp, skip POST)
- Else → Block 7

### Block 7: Build JSON Payload
- Type: `Expression`
- Maps each event to:
  ```json
  {
    "event_type": "app_focused" or "app_blurred",
    "app_package": "<packageName>",
    "occurred_at": "<ISO 8601 from timestampMs>"
  }
  ```
- Event type 1 (FOREGROUND) → `app_focused`
- Event type 2 (BACKGROUND) → `app_blurred`
- Wraps in: `{"platform": "android", "events": [...]}`

### Block 8: HTTP POST
- Type: `HTTP request`
- Method: POST
- URL: `{JARVIS_BASE_URL}/api/wellbeing/events`
- Headers: `Authorization: Bearer {JARVIS_DEVICE_TOKEN}`, `Content-Type: application/json`
- Body: JSON from Block 7
- Timeout: 30s

### Block 9: Check Response
- Type: `Variable value` condition
- Read HTTP status code into `LAST_HTTP_STATUS`
- If 202 → Block 10
- If 401 → Block 13
- Else → Block 11

### Block 10: Success — Update Timestamp
- Type: `Variable set`
- `LAST_FLUSH_TS_MS` = `FLUSH_END_MS`
- → Flow end

### Block 11: Transient Failure
- Type: `Log` (silent)
- Logs: "Wellbeing flush failed: HTTP {LAST_HTTP_STATUS}"
- `LAST_FLUSH_TS_MS` unchanged → next run retries
- → Flow end

### Block 12: No Events — Update Timestamp
- Type: `Variable set`
- `LAST_FLUSH_TS_MS` = `FLUSH_END_MS`
- → Flow end

### Block 13: Auth Failure
- Type: `Toast` notification
- Message: "Jarvis: device token revoked. Re-pair in Settings."
- → Flow end

### Block 14: Not Configured
- Type: `Toast` notification
- Message: "Jarvis: set JARVIS_DEVICE_TOKEN in flow variables."
- → Flow end

## Failure Modes

| Scenario | Behavior |
|----------|----------|
| Network down | Block 11 — LAST_FLUSH_TS_MS unchanged, next run retries |
| Token revoked | Block 13 — Toast shown, subsequent runs also toast until re-paired |
| Large catch-up (hours offline) | All accumulated events sent in one batch (up to 1000 cap) |
| App Statistics permission revoked | Block 4 fails → flow errors, user must re-grant |

## Data Flow

```
Android UsageStatsManager
    → App Statistics block (raw events with packageName, eventType, timestampMs)
    → Filter (drop system packages)
    → Map to Jarvis schema (app_focused/app_blurred + ISO timestamp)
    → HTTP POST /api/wellbeing/events (platform=android)
    → Server allowlist filters → rollups → summary()
    → Rail widget, AI grounding, journal enrichment
```
