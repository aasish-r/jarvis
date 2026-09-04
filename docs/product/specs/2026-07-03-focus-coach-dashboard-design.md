# Focus Coach Dashboard

**Date:** 2026-07-03
**Status:** Approved v1 foundation — to iterate on as real data flows in
**Scope:** Piece 5 of 5. Re-imagines the Fitness → Mental tab around coaching and trends, now that per-session data persists (Piece 2) and reality is visible (Piece 1).

## Goal

Turn the focus dashboard from a *today snapshot* into a *coach*. The surface answers three questions, in this order of priority:

1. **"What should I do differently?"** — data-derived suggestions, each citing its evidence.
2. **"Am I getting better?"** — two-week trends grounding the suggestions.
3. **"What actually happened today?"** — a drill-in, collapsed by default (today's reality already lives on the planner grid via Piece 1).

The whole point of capturing per-session data was to *observe trends*. A pure forensics view underuses that; a pure trend mirror leaves the user to draw conclusions. Jarvis's differentiator is the coach: turning "your afternoons collapse" into "schedule deep work before noon."

## Decisions (locked during brainstorm)

| Decision | Choice | Why |
|---|---|---|
| Dashboard purpose | Coach-first, trends-bodied, today-as-drill-in | "What do I do differently?" is the highest-value question; trends ground it; today is already on the planner. |
| v1 visual shape | Three stacked layers (suggestions / trend band / today) | Matches the approved mockup. Built on existing warm card style. |
| Insight generation | Rule-based signals + LLM-composed prose | Mirrors Jarvis's own split: `compute_insights` (deterministic) + `GoalNudgeComposer` (witness-framed text). No new pattern invented. |
| Per-session data source | `SessionFeedback` (Piece 2) + reality overlay data (Piece 1) | This dashboard is the primary consumer of both upstream pieces. |

## v1 Visual Shape (the approved mockup)

Three stacked sections, Jarvis warm-card style (`rounded-2xl`, `border-border-subtle`, `bg-bg-card`, serif headings, uppercase `tracking-[0.18em]` labels):

### ① Coach (top) — "For you this week"
Up to 3 insight cards. Each has: an icon, a one-line headline, 1–2 sentences of body, and an italicized **"why" line citing the evidence source** (e.g. *"based on focus_rating by time-of-day, last 2 weeks"*). The evidence citation is mandatory — a suggestion never appears without pointing at the trend band beneath it.

### ② Trend band (middle) — "Two-week trend"
Four panels:
- **Daily focus-quality sparkline** — one bar per day, height = mean `focus_rating` that day; bars below the user's rolling baseline render in the orange distraction color, the rest in calm blue; green for above-baseline.
- **Session follow-through ring** — `% done` over the window, with "N done · M missed" beneath.
- **Top ruptures** — top 3 distraction sources by open-count during focus blocks.
- **Plan vs reality** — planned hours vs focused hours for the window, with a one-line context note ("your best week" / "below your baseline").

### ③ Today drill-in (bottom) — collapsed
Today's resolved sessions with their outcome (`done`/`missed`) and the user's reflection (focus/work ratings + note). Collapsed by default; expanding reveals a per-session list. Exists because the dashboard is the natural home for "show me the session's outcome" — but today's *reality* (ticks/stripes) stays on the planner grid.

## Non-Goals (v1)

- **No real-time distraction alerts.** That's the distraction-watcher nudge (Piece 3). This dashboard is retrospective.
- **No editing** of sessions, feedback, or blocks from this surface. It's a mirror + coach. Editing happens on the planner grid and via the post-session ping (Piece 4).
- **No pre-computation/caching in v1.** Insights are computed on-demand (matching `compute_insights` and narration, which are never stored). If the computation proves expensive, cache later — `WeeklySummary`'s `(user_id, week_start)` upsert pattern is the precedent.
- **No fixed suggestion catalog.** v1 ships a small, hand-selected set of signal types (see Backend). The catalog grows as we see what real data supports — this is explicitly a "foundation to iterate on."
- **No removal of the existing `MentalFocusDashboard` until parity is checked.** The new dashboard *replaces* the Fitness→Mental tab, but the underlying `get_focus_dashboard` endpoint stays (the today drill-in and the progress calendar both consume it).

## Backend

### New endpoint

`GET /api/mental/focus-coach?weeks=2` (suggested; lives in `domains/mental/` beside `get_focus_dashboard`). Returns the assembled coach view:

```
FocusCoachResponse
├── suggestions: [FocusSuggestion]            ← the coach layer
├── trend: FocusTrend                          ← the trend band
│   ├── days: [{ date, focus_quality, work_quality, planned_min, focused_min, opens }]
│   ├── follow_through: { done, missed, rate }
│   ├── top_ruptures: [{ label, opens }]
│   └── plan_vs_reality: { planned_min, focused_min, note }
└── today: FocusCoachToday                     ← the drill-in
    ├── sessions: [{ block_id, title, start, end, status, feedback }]
```

The window defaults to 2 weeks (`weeks=2`); the suggestions layer may internally use a longer look-back (e.g. 14 sessions) for stability.

### The signal layer (rule-based, deterministic)

Mirror `compute_insights` (`backend/app/ai/insights.py`): pure functions over the data, no LLM, computed on-demand. Each signal returns a structured fact or `None`. Suggested home: `backend/app/domains/mental/coach_signals.py`. v1 signals:

1. **`time_of_day_quality`** — groups `SessionFeedback` by the block's start-hour bucket (morning <12, afternoon 12–17, evening ≥17) over the window. If any bucket's mean `focus_rating` differs from the user's overall mean by ≥1.0 with ≥3 sessions in each compared bucket, emit: `{headline, body, evidence: "focus_rating by time-of-day", comparison}`. This is the "schedule deep work before noon" signal.
2. **`top_rupture_source`** — from `wellbeing.summary(...).by_domain` over the window restricted to focus-block windows, the single source with the most opens. Emit if opens ≥ a threshold (v1: 20/week). Evidence: "wellbeing events during focus/task blocks."
3. **`reliable_category`** — the `effort_category` with the highest `done`-rate (min 5 sessions). Emits a *positive* signal ("you follow through on exercise"). Evidence: "session outcomes by effort_category."
4. **`follow_through_drop`** — if this window's follow-through rate is ≥15pts below the prior window's, emit a downward signal. Evidence: "session outcomes, this week vs last."

Each signal carries its own `evidence` string verbatim — this is what renders as the italicized "why" line. **No signal fires without enough data** (the min-session thresholds above); a new user sees an empty suggestions layer, not guesswork.

### The prose layer (LLM-composed)

Mirror `GoalNudgeComposer` (`backend/app/ai/goal_nudge_composer.py`). A `FocusCoachComposer` takes the structured signals + trend context and composes the human-readable `headline`/`body` for each, using `WITNESS_FRAMING` (`prompts.py:4`) for tone — describe effort, never grade, never shame. Falls back to the signal's raw templated strings if the LLM call fails (matching the nudge composer's string fallback). Audited via `log_llm_call`.

v1 keeps this thin: the *signal detection* is deterministic; the LLM only *words* the insight. This keeps cost and latency low and means the dashboard degrades gracefully to rule-based text if the LLM is unavailable.

### Trend aggregation

Two reusable additions to `domains/mental/service.py` (or a new `coach_aggregates.py`), both over the requested window:

- **Per-day focus series** — for each day in the window, mean `focus_rating` and `work_rating` from `SessionFeedback`, plus planned/focused minutes and opens derived from `wellbeing.summary(day, day, focus_blocks=...)` (the same call `get_focus_dashboard` makes, just looped per day — the established pattern at `progress/service.py:262`). Flag days below the user's rolling baseline.
- **Follow-through** — `GROUP BY date(status_set)` counts of `done`/`missed` `TimeBlock`s of type focus/task over the window. Single SQL query.

`top_ruptures` and `plan_vs_reality` come straight from `wellbeing.summary(start, end, focus_blocks=...)`'s `by_domain` and totals — no new aggregation needed.

### Today drill-in

Reuses the existing `get_focus_dashboard(day)` for the session list, enriched with each block's `status` and joined `SessionFeedback` (both added to the planner day-read by Piece 2). No new query.

## Frontend

Replaces the `MentalFocusDashboard` component rendered at `Fitness.tsx:78-85` when `tab === "mental"`. New component `FocusCoachDashboard.tsx`; new hook `useFocusCoach(weeks)` mirroring `useMentalFocusDashboard`. The today drill-in reuses a `SessionFeedbackForm` (Piece 2) if inline edit is desired later, but v1 is read-only here.

The existing `MentalFocusDashboard.tsx` and `useMentalFocusDashboard` are **not deleted** in v1 — the progress calendar and any other consumer still call `get_focus_dashboard`. Only the Fitness-tab rendering swaps to the coach view.

## Acceptance Criteria

1. `GET /api/mental/focus-coach?weeks=2` returns suggestions, trend, and today without error on a user with ≥2 weeks of session data.
2. A user with **fewer than the threshold sessions** sees an empty suggestions layer (not fabricated insights) and a trend band populated with whatever data exists.
3. Every rendered suggestion displays an evidence citation, and that citation matches the signal's `evidence` field.
4. The daily focus-quality sparkline renders one bar per day in the window; below-baseline days are visually distinct.
5. The follow-through ring's `%` matches `(done / (done + missed))` over the window.
6. The LLM prose layer degrades to deterministic templated text when the LLM call fails (verified by stubbing the client to raise).
7. The old `get_focus_dashboard` endpoint still works (progress calendar unaffected).
8. The today drill-in expands to show each session's status and feedback.

## Dependencies

- **Piece 2 (session lifecycle + feedback)** — hard dependency. The coach is meaningless without `SessionFeedback` ratings and session statuses. This is the primary reason Piece 2 is the keystone.
- **Piece 1 (reality overlay)** — soft dependency. `top_ruptures` and `plan_vs_reality` use the same wellbeing data; the per-day series is richer with it, but the signals can compute from feedback + block status alone if Piece 1 isn't built yet.
- **Existing wellbeing + mental + learnings domains** — read-only reuse. No changes to them.

## Out of Scope — Pointers to Sibling Pieces

- **Pieces 3 & 4** (pre-session nudge + dynamic replan, post-session reflection ping) are parked until the notifications foundation exists. When built, the post-session ping is what *populates* the `SessionFeedback` this dashboard reads — so the dashboard's data richness improves once Piece 4 ships, but the dashboard ships first.
