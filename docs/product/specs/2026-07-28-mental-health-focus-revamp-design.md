# Mental Health Focus Revamp

**Date:** 2026-07-28  
**Status:** Approved design — ready for implementation planning  
**Scope:** Make Mental Health the detailed focus and distraction analysis surface; keep Planner schedule-first with only focus-relevant summary data.

## Goal

The product needs one consistent answer to two different questions:

- **Planner:** “Am I meeting today’s required focus time, and did I get distracted during planned focus?”
- **Mental Health:** “What distracted me across the day, are the patterns improving, and what does the multi-day evidence suggest?”

Planner retains its anonymous raw timeline markers. It no longer shows source names, app-open counts, or day-wide distraction totals. Mental Health becomes the home for those details.

## Locked Decisions

1. The Mental Health Focus tab is ordered **day data → coaching narrative → progress dashboard**.
2. The coaching narrative must use multi-day trend evidence; it must not infer a conclusion from one day alone.
3. Guideline adherence is evidence-first. If a guideline cannot be evaluated from an explicit rule and existing data, show **Awaiting evidence**, never a guessed pass/fail result.
4. V1 only recognizes explicit daily focus-duration targets. It does not create a generic guideline-evaluation engine.
5. If multiple active focus-duration targets apply to the selected day, use the highest target. This prevents overlapping text guidelines from double-counting the same focus time.
6. Planner keeps raw, source-agnostic timeline markers. It removes app/domain labels, source lists, open counts, and day-wide distraction totals from its rail.
7. No new ingestion pipeline, database tables, charting library, or generalized rule framework.

## Current Assets To Reuse

- `GET /api/mental/focus-dashboard?date=` already computes planned focus, actual focus, in-block distraction, per-block data, source-normalized day distractions, and focus habits.
- `GET /api/mental/focus-coach?weeks=` already supplies two-week focus trends, plan-versus-reality totals, top ruptures, follow-through, and narrative suggestions.
- `DayPlan.digital_wellbeing` already supplies timeline marker segments and per-focus-block compliance to Planner.
- Text-first active guidelines already carry `text`, `dow_mask`, and `is_hard`; planner returns the existing guideline list for the selected day.
- `MentalFocusDashboard`, `FocusCoachDashboard`, `DigitalWellbeingRailCard`, and `GuidelinesProgress` provide useful rendering pieces, but the current routes do not compose them into the requested information hierarchy.

## Information Architecture

### Planner: compact focus summary

The existing Planner layout remains. Keep `PlannerDistractionOverlay` exactly source-agnostic and timeline-only.

Replace the detail-oriented Digital Wellbeing rail content with a compact **Focus today** card:

- **Required focus** — the explicit target for this day, e.g. `4h`; `Not set` when no target can be established.
- **Today focus** — actual focus minutes using the shared metric below.
- **Distracted in focus** — distraction minutes overlapping focus/task blocks only.
- **Per-block status** — optional compact rows/labels: `Clean` or `18m distracted`.

Do not render in Planner:

- app/domain names
- opens
- day-wide distracted minutes
- ranked sources
- source-level explanation text

The existing timeline markers remain across the day, including distraction outside focus blocks. They remain anonymous and non-interactive.

### Mental Health: Focus tab

Add selected-date navigation to the Focus tab. Today is the default; prior dates are selectable. The existing Issues tab stays unchanged.

#### 1. Day data

The top section is evidence, not interpretation:

- Required focus, today focus, and in-block distraction stat cards.
- Focus/task-block list with planned duration, focused duration, and `Clean` / `Xm distracted`. Do not put source names in this list.
- **Day-wide distraction analysis** with total duration, open count, ranked normalized sources, and a compact time-of-day representation using the existing day segments/by-hour data.
- **Guidelines today** listing every active guideline that applies on the selected date:
  - Explicit focus target: `On track` when actual focus meets target; otherwise `Behind by Xm`.
  - All other generic text guidelines: `Awaiting evidence`; V1 does not surface a generic pass/fail evaluator.
  - Link to `/guidelines` for editing; no duplicate management UI.
- Existing focus habits remain in this evidence section, since their completion evidence is direct (manual or journal).

#### 2. Coaching narrative

Show at most three short coaching observations. Each observation is generated from or falls back to the existing trend/signal read model and includes its evidence in muted copy, for example: `Afternoon focus is lower on 6 of the last 10 tracked days.`

The narrative appears before the charts in the page, but is calculated from the multi-day progress data described below. It can discuss a source or time-of-day pattern only when that pattern exists in the selected trend window. It must not assert guideline adherence beyond the evidence status above.

#### 3. Progress dashboard

Show a compact default two-week dashboard that allows the user to verify the narrative:

- daily actual focus against the current explicit focus target, when present
- daily in-block distraction minutes
- daily day-wide distraction minutes and daily open count
- recurring top distraction sources over the window
- focus-block follow-through and plan-versus-reality summary already produced by the coach read model

No separate analytics route or generalized dashboard framework is introduced.

## Shared Read Model

Create a single focused backend assembly service that both surfaces consume. It may extend the mental domain service; it must not make Planner query wellbeing tables directly.

### Metric definitions

| Field | Definition |
|---|---|
| `required_focus_minutes` | Highest recognized explicit focus-duration target among active, date-applicable guidelines; otherwise `null`. |
| `today_focus_minutes` | Existing `actual_focus_minutes`: qualified planner focus/task duration minus in-block distraction, clamped at zero, plus confirmed/pending-review manual focus logs. |
| `in_block_distraction_minutes` | Sum of distraction overlap with qualified focus/task blocks only. |
| `day_distraction_minutes` | Existing wellbeing selected-day `lost_minutes`, across all sources and times. |
| `focus_block_status` | `clean` when no overlap; `distracted` when overlap is positive. |

### Explicit target recognition

Use a deliberately narrow deterministic parser. Recognize a guideline only when its text explicitly names focus/deep-work time and a daily duration, for example:

- `Focus for 4 hours a day`
- `4h of deep work daily`
- `Do 120 minutes focused work per day`

The parser returns `null` for ambiguous or non-focus text. It does not use an LLM, mutate the guideline, store inferred semantics, or evaluate generic language such as `be more focused`.

### Response shape

Expose `GET /api/mental/focus-overview?date=YYYY-MM-DD&weeks=2` for the selected day and its trend window. It is the single query for the Mental Health Focus page. A representative shape:

```json
{
  "date": "2026-07-28",
  "focus_summary": {
    "required_focus_minutes": 240,
    "today_focus_minutes": 222,
    "in_block_distraction_minutes": 18,
    "blocks": [{"id":"...","status":"distracted","distraction_minutes":18}]
  },
  "day_distractions": {
    "minutes": 49,
    "opens": 21,
    "sources": [],
    "segments": []
  },
  "guidelines": [{"id":"...","text":"Focus for 4 hours a day","status":"behind","detail":"18m remaining"}],
  "habits": [],
  "progress": {"days": [], "top_sources": [], "follow_through": {}},
  "coaching": []
}
```

Planner receives only `focus_summary` on the existing DayPlan response. Do not duplicate a second calculation in TypeScript.

## Data Flow

```text
Planner blocks + feedback ─┐
Wellbeing sessions ────────┼─> shared focus summary ─> Planner focus card
Active guideline text ─────┤                         └> Mental day evidence
Mental focus logs/habits ──┘                                      │
Wellbeing history + focus history ────────────────────────────────┼─> progress
                                                                    └> grounded coaching narrative
```

## Error and Empty-State Behavior

- No active explicit focus target: show `Required focus — Not set`; all generic guidelines remain visible with `Awaiting evidence`.
- No focus/task blocks: `Today focus` may still include manual focus logs; in-block distraction is `0m`; the block list explains there were no planned focus blocks.
- No wellbeing data: retain planner blocks and focus totals; day-wide distraction and source sections use a muted no-data state.
- No historic data: the coach section says there is not enough history yet; do not fabricate trends.
- Future date: read-only empty metrics and no day-wide markers; no inference.
- Read-model error: keep the page shell and provide a retry state; do not fall back to unrelated client-side calculations.

## Accessibility and Visual Direction

- Preserve the current warm, card-first Jarvis style used by Mental Health and Planner.
- Stat cards use text labels and values, not color alone.
- Charts/timelines include textual summaries and accessible labels.
- Timeline markers remain `pointer-events-none` so planner editing is never affected.
- Status labels use words (`Clean`, `Distracted`, `On track`, `Behind`, `Awaiting evidence`) in addition to color.

## Verification

Backend tests:

- explicit focus-target parser: valid formats, irrelevant text, inactive/day-inapplicable guideline, and multiple target max selection
- focus summary metric assembly: in-block versus day-wide distraction separation, manual focus contribution, clean/distracted status
- guideline evidence: on-track, behind, and awaiting-evidence states
- trend/coaching payload: no-history fallback and evidence fields
- planner DayPlan exposes only focus-summary data while preserving timeline segments

Frontend tests:

- Planner focus card renders only the four approved metrics and never source/open/day-wide detail
- Planner markers still render and remain pointer-safe
- Mental Health ordering: day data, coaching narrative, then progress
- guideline status labels and no-data states
- source-level distraction detail appears on Mental Health, not Planner

Browser verification:

- authenticated Planner check with markers, focus summary, clean and distracted block cases
- authenticated Mental Health check for date navigation, source detail, guideline status, coaching evidence, trend chart, and narrow/mobile layout

## Acceptance Criteria

1. Planner retains anonymous day timeline markers.
2. Planner shows required focus, today focus, in-block distraction, and optional per-block status only.
3. Planner never renders app/domain names, opens, source rankings, or day-wide distracted totals.
4. Mental Health shows day evidence first, then trend-grounded coaching, then progress evidence.
5. Mental Health owns all source-level and day-wide distraction analysis.
6. The only new guideline evaluation is explicit daily focus-duration target recognition.
7. Every unmeasurable guideline reads `Awaiting evidence`, never pass/fail.
8. Planner and Mental Health use the same backend metric definitions.
9. Existing Issues tab, distraction ingestion, guideline management, and planner editing behavior remain intact.
