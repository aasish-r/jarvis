---
title: Focus & Flow page — concept-level decisions
date: 2026-05-21
context: Captured from /gsd:explore session about a "mental wellbeing" surface that pivoted to focus/overwhelm/plan-adherence. To be read by the *next-next* milestone (after Daily Planner ships).
status: concept-locked, awaiting prerequisite milestone
---

# Focus & Flow page — concept

## What this page is for

A **reflection-first, AI-interpreted** surface that answers:

- Am I actually doing what I planned today?
- Am I focused or fragmented?
- Am I drowning?
- What should I change to make it smoother?

It is **not** a mood-tracking page (the user explicitly rejected mood-as-the-frame). Mood may surface as a lagging-indicator tile in a later iteration but is not core.

## Reading style

- **Reflection-first.** Capture happens elsewhere (journal extraction, Telegram, mental_fitness_logs already-existing patterns). The page is a *reading* surface like Today.tsx and WeeklySummary.tsx — not a form.
- **AI-interpreted, insight-rich.** Page leads with an AI narrative paragraph + supporting structured tiles. Generic mood-horoscope content is the failure mode to avoid; every claim must be grounded in real domain data via service functions.
- **Mirror + Suggest modes** for v1. Plan mode (reshape user's schedule) deferred to a later milestone.

| Mode | Output style |
|---|---|
| Mirror | "Distraction time was 2h yesterday vs 40min on your best days." Just shows the pattern. |
| Suggest | "Your best days had a morning walk. Schedule one for tomorrow?" One specific change. |
| Plan (deferred) | Active schedule reshaping with approval flow. |

## Three core signals (composite, computed live)

| Signal | Definition (strawman, accepted) | Inputs |
|---|---|---|
| **Focus** | (focus-block time − distraction time within blocks) / focus-block duration | Scheduled tasks (as blocks), `wellbeing.summary()` for distraction, `mental_fitness_logs.distraction_count` + `flow_state` |
| **Overwhelm** | Composite of: P1 slippage, attention fragmentation during focus blocks, journal language signals ("can't keep up", "drowning"). **Backlog growth excluded** per user. | tasks domain (slippage), wellbeing (fragmentation), journal extraction (language) |
| **Plan adherence** | % of P1+P2 scheduled-today tasks completed, rolled up daily and weekly | tasks domain |

### Operational notes
- **Focus blocks are regular scheduled tasks** — no new schema, no `kind` field. Whatever the user schedules with a start_time + duration counts. (Keeps tasks heterogeneous, mirrors how user already thinks about their day.)
- **Reasons for slippage are journal-extraction-inferred.** When journal text mentions illness, spouse fight, etc., extraction tags the day's slippage as *contextually-explained* rather than *unexplained*. The Focus page treats those days softly. **No separate "log a reason" UI.** This is the single most important behavioral guarantee — without it the page nags on hard-life days.

## Lean v1 scope (4 phases)

1. Focus page IA + skeleton — reads existing data, no AI yet
2. Focus / overwhelm / plan-adherence signal computation — composite scores from existing domains
3. AI narrative — mirror mode — paragraph + structured tiles, grounded in real signals
4. Journal extraction extensions — infer focus/overwhelm/slippage-reason signals from prose; Telegram mental capture (mirror fitness pattern)

## Architecture / boundary notes

- **Mental domain stays mis-named for what we want.** `mental_fitness_logs` keeps its name — focus sessions ARE mental-fitness sessions. Just don't name the *page* "Mental".
- **Wellbeing reads still go through `wellbeing.summary()` only.** Future-extraction boundary preserved.
- **Cross-domain reads use late-binding imports** (extraction.py:79-86 pattern). V1-only users never hit this code path.
- **Mood-impact-of-yoga/walks/workouts tiles are explicitly deferred** to a "Rich" follow-up scope — see seed `mood-impact-tiles`.
- **AI outputs should be structured, not just prose.** Format like `{type: "suggestion", text: "...", action: "schedule_walk"}`. Makes wiring to Bell + Telegram trivial when Suggest mode v2 lands. See seed `focus-suggest-bell-wiring`.

## Naming

The page name "Mental" is rejected (user dropped the mood framing). "Wellbeing" is taken by the browser-attention sensor. Working name is **Focus** or **Focus & Flow** — final naming defers to /gsd:sketch when real visuals exist.

## Prerequisite

This page depends on the **Daily Planner milestone** landing first (Phase 3 + 3.5 area):

- Slot events + end-of-slot check-ins → "did I keep my plan?" data
- Daily retro → already an aggregator we can read into the Focus page narrative
- Tasks with start_time + duration → focus-block math denominator
- Cron infra → may be needed for end-of-day Focus-page-narrative pre-generation

Building this page before those land is building on sand. Hence: this concept is a seed (`focus-flow-page.md`) triggered when the planner milestone ships.

## What we said NO to (in this session)

- Mood as the frame — focus/overwhelm/adherence is the real frame
- Backlog-growth signal for overwhelm — only plan slippage counts
- A separate "log a reason" UI for slippage — journal extraction handles it
- Plan mode for v1 — Mirror + Suggest only
- Bell + Telegram wiring for v1 suggestions — structured AI outputs make this a v2 followup
- Mood-impact tiles for v1 — deferred to Rich-scope iteration

## Conversation pointer

This concept was crystallized during a /gsd:explore session on 2026-05-21. The pivot from "mood tracking" to "focus tracking" happened in exchange #4 of that session and reframed the entire page.
