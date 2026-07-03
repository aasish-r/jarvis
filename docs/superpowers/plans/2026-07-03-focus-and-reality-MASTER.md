# Focus & Reality — Master Implementation Plan

**Date:** 2026-07-03
**Purpose:** Index that ties together the four implementation plans for the focus & reality initiative, documents the dependency graph and parallelization strategy, and sequences the work into buildable waves. This is the entry point for execution; each sub-plan is the source of truth for its piece.

---

## The Initiative

Five connected features (plus one foundation) that turn Jarvis from a *planner* into a system that knows *where your attention actually went*, *how each session really went*, and *what to do differently next time*.

| Plan | Spec | What it builds |
|---|---|---|
| `2026-07-03-planner-reality-overlay.md` | Piece 1 | Inline overlay on planner blocks: app-opens (ticks), sustained slips (stripes), time-lost summary chip. |
| `2026-07-03-session-lifecycle-feedback.md` | Piece 2 (keystone) | Session statuses (`done`/`missed`), `SessionFeedback` table, feedback→Learning extraction, auto-miss sweep. |
| `2026-07-03-focus-coach-dashboard.md` | Piece 5 | Re-imagined Mental tab: coach suggestions (rule-based + LLM prose), trend band, today drill-in. |
| `2026-07-03-notifications-foundation.md` | Foundation B | Web Push + FCM + minute-tick dispatch job. The pipe Pieces 3 & 4 will call. |

Pieces 3 (pre-session nudge + dynamic replan) and 4 (post-session reflection ping) are **not yet planned** — they depend on Foundation B and need their own brainstorm. See the spec's master doc.

---

## Dependency Graph

```
   Foundation B (notifications) ──────┐
       │ independent                  │
       ▼                              ▼
   Piece 1 (reality overlay)     Piece 3 (pre-session nudge + replan)  [not yet planned]
       │ independent                  │ needs: Foundation B + Piece 2 + conversation UI
       ▼                              │
   Piece 2 (session lifecycle ────────┤
            + feedback)  ← KEYSTONE   │
       │                              │
       ├──► Piece 4 (post-session reflection ping)  [not yet planned]
       │        needs: Foundation B + Piece 2
       │
       └──► Piece 5 (focus coach dashboard)
                needs: Piece 2 (hard); Piece 1 (soft)
```

**Key facts for parallelization:**
- **Pieces 1 and Foundation B are fully independent** — they share no code and no data model. They can be built in parallel immediately, by different agents.
- **Piece 2 is the keystone.** Pieces 3, 4, and 5 all read its `SessionFeedback` and `status` data.
- **Piece 5 needs only Piece 2** (data). It does *not* need notifications.
- **Piece 5's Task 1 is a prerequisite gate** — it verifies Piece 2's schema exists before proceeding. The plan will fail fast if Piece 2 isn't built.

---

## Execution Strategy: Three Parallelizable Waves

### Wave 1 — Foundations (no dependencies; start now, in parallel)

Two independent chunks. **Different agents, no coordination needed.**

| Chunk | Plan | Est. complexity | Notes |
|---|---|---|---|
| **1A** | `2026-07-03-planner-reality-overlay.md` | Low–medium | Read-only on existing wellbeing data. Lowest risk, highest "wow." Good first chunk. |
| **1B** | `2026-07-03-notifications-foundation.md` | High | New deps (`pywebpush`, `firebase-admin`), service worker, FCM on Android. Heaviest infra but unblocks 3 & 4. Android slice is manual-verification only. |

**These two can be assigned to two agents simultaneously.** They touch different parts of the codebase (reality overlay: `mental/` + `planner/` + `GridBlock.tsx`; notifications: new `notifications/` domain + `scheduler.py` + `Settings.tsx` + Android). No merge conflicts expected.

### Wave 2 — The keystone + its first payoff

Piece 2 must land before Piece 5. They can overlap: Piece 5's backend trend-aggregation work can begin against Piece 2's schema even before Piece 2's endpoints are polished, but **Piece 5's Task 1 gate will block the full build until Piece 2's models exist.**

| Chunk | Plan | Depends on | Notes |
|---|---|---|---|
| **2A** | `2026-07-03-session-lifecycle-feedback.md` | (nothing in Wave 1) | The keystone. Backend-led: migration + model + service + endpoints + auto-miss sweep + feedback→Learning. Frontend is minimal (status cues + reusable form). |
| **2B** | `2026-07-03-focus-coach-dashboard.md` | **Piece 2 (hard)** | The visible payoff. Frontend-led once 2A's schema is fixed. Rule-based signals + LLM prose + trend band. |

**Recommended approach:** assign 2A first. Once 2A's Task 1–3 (migration + models + schemas) are committed, 2B can start in parallel with 2A's remaining tasks, since 2B's backend work (signals, composer, trend aggregation) only needs the schema, not the endpoints.

### Wave 3 — Nudges (needs Foundation B + Piece 2; not yet planned)

| Chunk | Plan | Depends on | Status |
|---|---|---|---|
| **3A** | *(post-session reflection ping — to be planned)* | Foundation B + Piece 2 | Start here in Wave 3. Small once Foundation B is live. |
| **3B** | *(pre-session nudge + dynamic replan — to be planned)* | Foundation B + Piece 2 + conversation surface (new UI) | Build last. Re-brainstorm fully first. |

**Why 3A before 3B:** the reflection ping is one notification → one screen (the feedback form). It exercises the notification foundation with real content and is small. The pre-session nudge needs a *conversation surface* (net-new UI) and is the hardest piece in the initiative.

**To plan Wave 3:** resume the brainstorm with another agent. The trigger is Foundation B going live. Read `docs/superpowers/specs/2026-07-03-focus-and-reality-MASTER.md` for the parked concepts and open design questions.

---

## Parallelization at a Glance

```
Timeline →

Agent 1:  [Wave 1A: reality overlay ████████] → [Wave 2A: session lifecycle ████████████]
Agent 2:  [Wave 1B: notifications ████████████████] → [Wave 2B: coach dashboard* ██████████]
                                                              * starts after 2A's schema lands

                                     ↓
                              [Wave 3: brainstorm + plan, then build]
```

Two agents can work simultaneously from the start. A third agent could pick up Wave 2B once 2A's schema is committed. The only hard sync point is **2A's Task 1–3 (Piece 2's migration + models + schemas) must be committed before 2B starts**.

---

## How to Execute Each Plan

Each sub-plan follows the same structure (from the `writing-plans` skill):
1. **Header** — goal, architecture, tech stack.
2. **File Structure** — every file to create/modify.
3. **Tasks** — bite-sized TDD steps: write failing test → verify fail → implement → verify pass → commit.

**Execution modes (from each plan's header):**
- **Subagent-driven** (recommended): dispatch a fresh subagent per task, review between tasks.
- **Inline:** execute tasks in-session with checkpoints.

Each plan is self-contained — an agent can pick up any plan with zero prior context, as long as its dependencies are met.

---

## Commit Hygiene

Each plan's tasks end with a commit. The commit messages follow the existing repo convention (`feat:`, `test:`, `chore:`, `docs:`). The AGENTS.md rule applies: **always run linters before committing.**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
```

---

## Verification Before Completion

After each wave, before declaring it done:
1. Run the full test suites for both backend and frontend.
2. Confirm no regressions in unrelated domains (especially the planner, mental, and progress domains that the new code touches).
3. Walk through the spec's acceptance criteria — each plan's final task lists which test covers which AC.

---

## Entry Points

- **To start Wave 1A:** open `2026-07-03-planner-reality-overlay.md`. No prerequisites.
- **To start Wave 1B:** open `2026-07-03-notifications-foundation.md`. Do Task 0 (VAPID + Firebase setup) first.
- **To start Wave 2A:** open `2026-07-03-session-lifecycle-feedback.md`. No prerequisites (independent of Wave 1).
- **To start Wave 2B:** open `2026-07-03-focus-coach-dashboard.md`. **Verify Piece 2 is built first** — Task 1 is the gate.
- **To plan Wave 3:** read `docs/superpowers/specs/2026-07-03-focus-and-reality-MASTER.md`, then brainstorm Pieces 3 & 4 with another agent.

---

## Specs (for reference, not execution)

The approved designs that these plans implement:
- `docs/superpowers/specs/2026-07-03-planner-reality-overlay-design.md`
- `docs/superpowers/specs/2026-07-03-session-lifecycle-feedback-design.md`
- `docs/superpowers/specs/2026-07-03-focus-coach-dashboard-design.md`
- `docs/superpowers/specs/2026-07-03-notifications-foundation-design.md`
- `docs/superpowers/specs/2026-07-03-focus-and-reality-MASTER.md` (the master spec & decomposition)
