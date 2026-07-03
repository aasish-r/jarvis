# Focus & Reality — Master Spec & Decomposition

**Date:** 2026-07-03
**Status:** Living index. Four sub-specs approved and committed; two pieces parked for later.
**Purpose:** Ties together the five connected features you described into a single initiative, documents the dependency graph, and sequences them into buildable chunks. This is the entry point; each sub-spec is the source of truth for its piece.

## The Vision (as you described it)

A connected system that surfaces *where your attention actually went* during the day, captures *how each focus session really went*, *nudges you before* a session to put your phone away (and holds a short conversation if you're wavering), *pings you after* to reflect, and *turns all of that into trends and coaching* instead of leaving you to interpret raw numbers.

## The Five Pieces + One Foundation

| # | Piece | Status | Spec |
|---|---|---|---|
| 1 | Planner reality overlay | ✅ Approved | `2026-07-03-planner-reality-overlay-design.md` |
| 2 | Session lifecycle + per-session feedback | ✅ Approved (keystone) | `2026-07-03-session-lifecycle-feedback-design.md` |
| 5 | Focus coach dashboard | ✅ Approved (v1 foundation) | `2026-07-03-focus-coach-dashboard-design.md` |
| B | Notifications foundation | ✅ Approved | `2026-07-03-notifications-foundation-design.md` |
| 3 | Pre-session nudge + dynamic replan | ⏳ Parked — needs Foundation B | (concept below) |
| 4 | Post-session reflection ping | ⏳ Parked — needs Foundation B + Piece 2 | (concept below) |

## Dependency Graph

```
   Foundation B (notifications) ──────┐
       │ independent                  │
       ▼                              ▼
   Piece 1 (reality overlay)     Piece 3 (pre-session nudge + replan)
       │ independent                  │ needs: Foundation B + Piece 2
       ▼                              │ needs: conversation surface (new UI)
   Piece 2 (session lifecycle ────────┤
            + feedback)  ← KEYSTONE   │
       │                              │
       ├──► Piece 4 (post-session reflection ping)
       │        needs: Foundation B + Piece 2
       │
       └──► Piece 5 (focus coach dashboard)
                needs: Piece 2 (hard); Piece 1 (soft)
```

**Key facts:**
- **Pieces 1 and B are fully independent** — they share no code and no data model. They can be built in parallel immediately, by different agents.
- **Piece 2 is the keystone.** Pieces 3, 4, and 5 all read its `SessionFeedback` and `status` data. Build it second (after or alongside 1/B).
- **Piece 5 needs only Piece 2** (data). It does *not* need notifications. It can ship as soon as 2 is live.
- **Pieces 3 & 4 need Foundation B.** They cannot ship until notifications exist. This is the only hard sequencing wall.
- **Piece 3 is the heaviest** — it additionally needs a *conversation surface* (chat-style UI on web + Android) that does not exist anywhere in the codebase today.

## Build Sequence (Recommended)

Three parallelizable waves, respecting dependencies:

### Wave 1 — Foundations (no dependencies; start now, in parallel)

| Chunk | Spec | Notes |
|---|---|---|
| **1A. Reality overlay** | Piece 1 | Read-only on existing wellbeing data. Lowest risk, highest "wow." Good first chunk. |
| **1B. Notifications foundation** | Foundation B | New deps (`pywebpush`, `firebase-admin`), service worker, FCM on Android. Heaviest infra work but unblocks 3 & 4. |

These two share nothing. Different agents, no coordination needed.

### Wave 2 — The keystone + its first payoff

| Chunk | Spec | Notes |
|---|---|---|
| **2A. Session lifecycle + feedback** | Piece 2 | The keystone. Backend: statuses, `SessionFeedback` table, endpoints, auto-miss sweep, feedback→Learning extraction. Frontend: status cues, reusable feedback form. |
| **2B. Focus coach dashboard** | Piece 5 | *Can start as soon as 2A's backend is live* — it only reads 2A's data. The visible payoff for all the data capture. |

2B depends on 2A's data model but not its UI. They can overlap: 2B's backend work (trend aggregation, signals) can begin against 2A's schema even before 2A's endpoints are polished.

### Wave 3 — Nudges (needs Foundation B + Piece 2)

| Chunk | Spec | Notes |
|---|---|---|
| **3A. Post-session reflection ping** | Piece 4 (concept) | **Start here in Wave 3.** Simpler than 3B — one notification at `ends_at`, opens the feedback form. Validates the whole notification pipe end-to-end with real content. Populates the `SessionFeedback` the dashboard reads. |
| **3B. Pre-session nudge + dynamic replan** | Piece 3 (concept) | **Build last.** Requires Foundation B + Piece 2 + a new conversation surface. The most ambitious piece. |

**Why 3A before 3B:** the post-session ping is a single notification → single screen (the feedback form). It exercises the entire notification foundation with real content and is small to build. The pre-session nudge is a notification → *conversation* (capture reason, nudge, replan) — that conversation surface is net-new UI and the hardest part of the whole initiative. Doing 3A first de-risks the notification pipe before tackling the conversation.

## Parked Pieces — Concepts for Later Brainstorm

These are *not* full specs. They capture enough that a future brainstorm (with another agent) can resume without re-discovery. The trigger to spec them is: **Foundation B is live** (3A and 3B both become buildable).

### Piece 4 — Post-session reflection ping (concept)

**What:** A notification at session end (`ends_at`) prompting the user to log how it went.

**Why it's parked:** Needs Foundation B (notifications) and Piece 2 (the `SessionFeedback` it writes). Neither is a *design* unknown — the brainstorm already decided the feedback shape (two taps + free-text → Learning). The only open design question is *tone and copy* of the notification itself, which is quick to resolve when it's built.

**Shape (decided):**
- Trigger: scheduled via `NotificationService.schedule(send_at=block.ends_at, kind="post_session_ping", ref_id=block.id)` at the moment a block becomes `done` or at plan-generation time.
- Deep-link opens the `SessionFeedbackForm` (from Piece 2) pre-loaded with that block.
- If the user ignores it, the auto-miss sweep (Piece 2) closes the loop with `status="missed"` — no feedback row, and that's fine.
- **Reuse:** this is the canonical way `SessionFeedback` rows get created. The dashboard (Piece 5) and the Planner agent's learnings both benefit once this ships.

**Open design questions for the future brainstorm:**
- Notification copy: one warm line, or personalized to the block? (e.g. "How did *'Deep work — spec draft'* go?")
- Snooze: allow "remind me in 10 min," or treat dismissal as "I'll do it later"?
- Should the ping fire only for `done` sessions, or also nudge resolution of `planned` sessions that just ended?

### Piece 3 — Pre-session nudge + dynamic replan (concept)

**What:** A notification 5 min before session start: *"Deep work starts in 5 min — put your phone away."* If the user engages and is wavering, hold a short conversation: capture the reason, then use the task's *why*, the user's learnings, and the goal context to nudge them into doing it (or doing a shorter version). "Dynamic replan."

**Why it's parked:** Needs Foundation B, Piece 2, *and* a new conversation surface that doesn't exist. This is the single biggest piece of net-new UI in the initiative. It deserves its own full brainstorm — the nudge tone, the conversation flow, the replan UX, and how/whether to escalate are all open design questions with multiple valid answers.

**Shape (partially decided):**
- Trigger: `NotificationService.schedule(send_at=block.starts_at - 5min, kind="pre_session_nudge", ref_id=block.id)` when a plan is committed or a block is created.
- If user taps through and *accepts* → nothing more. Mark `status` in-progress-via-window (derived; see Piece 2). Done.
- If user indicates reluctance → open the conversation surface. Capture the reason (free text + quick chips: "tired", "not enough time", "interruption", "don't see the point").
- Replan options to explore (decision for the future brainstorm):
  - **Shorten** — "Do 25 min instead of 90?" (shrinks `ends_at`).
  - **Swap** — reschedule to a better slot today/tomorrow.
  - **Skip with learning** — record why, feed a Learning, don't shame.
  - **Just start** — a gentle re-frame using the task's `why` + relevant learnings, then go.
- The Planner agent (`DayPlanner`) is the engine for any actual replanning — reuse its proposal/accept flow rather than inventing a new plan-edit path.

**Open design questions for the future brainstorm (substantial):**
- Conversation tone & escalation: how many turns before backing off? When does the agent stop pushing?
- Where does the conversation live? (Modal over the planner? Dedicated chat view? Android-only thread?) This is the biggest unknown.
- Should the nudge respect a "I'm in flow" state (i.e. suppress if the user is clearly already focused, per Piece 1's live data)?
- Distraction-watcher extension: the original idea included nudging *mid-session* if too many app opens occur. That's a separate trigger (`kind="distraction_warning"`) using Piece 1's live rupture count — worth folding into the same conversation surface, but it's a distinct feature.

**Resume hint for the future brainstorm:** this piece is closer to Jarvis's *agent* identity than any other — it's the one where the AI holds a real conversation to help the user follow through. Worth the design care.

## Per-Chunk Handoff Notes

Each chunk is sized to be picked up by a single agent (you mentioned taking pieces up separately). Notes for whoever picks up each:

- **1A (reality overlay):** Self-contained. Read existing `WellbeingEvent` data; the main work is *exposing per-open records* instead of the current aggregates, plus the `GridBlock` overlay rendering. Spec has acceptance criteria. No new tables.
- **1B (notifications):** Heaviest new infra. New deps, new domain, service worker, Firebase project (non-code setup). Spec's Acceptance Criteria double as a definition-of-done. Budget time for the Firebase console setup — it's the one non-code dependency.
- **2A (session lifecycle):** Backend-led. New statuses + `SessionFeedback` table + migration + endpoints + auto-miss sweep job + feedback→Learning LLM extraction. The extraction reuses `GoalNudgeComposer`'s pattern. Frontend is minimal (status cues + reusable form); the *surfaces* that use the form come in Wave 3.
- **2B (coach dashboard):** Frontend-led once 2A's schema is fixed. Backend signals mirror `compute_insights`; prose mirrors `GoalNudgeComposer`; trends reuse `wellbeing.summary()` and the per-day loop from `progress/service.py`. Spec marks it a "v1 foundation to iterate on" — expect the suggestion catalog to grow with real data.
- **3A (reflection ping):** Small, once Foundation B is live. It's the first real notification *content*. Mostly wiring + copy.
- **3B (nudge + replan):** Largest. Re-brainstorm fully before building — the conversation surface is net-new and the design choices are consequential.

## What Was Decided vs. Deferred (cheat sheet)

| Decision | Status |
|---|---|
| Session = focus + task blocks | ✅ decided (Piece 2) |
| States: planned → done \| missed \| cancelled (no in_progress; live is derived) | ✅ decided (Piece 2) |
| Feedback = two taps (focus, work) + optional free-text → Learning | ✅ decided (Piece 2) |
| Feedback in separate `SessionFeedback` table (outcome vs reflection separated) | ✅ decided (Piece 2) |
| Reality overlay = inline (Option A): ticks + stripes (5-min rule) + always-shown expanded summary | ✅ decided (Piece 1) |
| Dashboard = coach-first, trends-bodied, today-as-drill-in | ✅ decided (Piece 5) |
| Insight gen = rule-based signals + LLM-composed prose | ✅ decided (Piece 5) |
| Web channel = Web Push; Android channel = FCM | ✅ decided (Foundation B) |
| Notification model = one-way alert + deep-link (option A) | ✅ decided (Foundation B) |
| Trigger = APScheduler dispatch job over persisted Notification rows | ✅ decided (Foundation B) |
| Pre-session nudge tone, conversation flow, replan options, conversation surface location | ⏳ deferred to Piece 3 brainstorm |
| Post-session ping copy & snooze behaviour | ⏳ deferred to Piece 4 brainstorm |
| Mid-session distraction-watcher nudge | ⏳ deferred (folded into Piece 3 concept) |

## Entry Points for the Future Brainstorm

- **To start Piece 3:** read this master spec + Foundation B spec + Piece 2 spec, then brainstorm the conversation surface and replan UX. The hardest open question is *where the conversation lives*.
- **To start Piece 4:** read this + Foundation B + Piece 2. It's small; mostly copy decisions and wiring.
- **To build any approved chunk:** the sub-spec is self-contained and has Acceptance Criteria.
