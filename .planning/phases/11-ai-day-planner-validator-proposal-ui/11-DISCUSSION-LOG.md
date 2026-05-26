# Phase 11: AI Day Planner + Validator + Proposal UI - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-26
**Phase:** 11-ai-day-planner-validator-proposal-ui
**Areas discussed:** Proposal UI interaction model, Validator rules + retry flow, LLM prompt context strategy, Plan-my-day trigger + state lifecycle

---

## Proposal UI Interaction Model

### Q1: How should proposed AI blocks appear on the planner grid?

| Option | Description | Selected |
|--------|-------------|----------|
| Overlay with distinct styling | Proposed blocks on same grid with dashed border + translucent gold fill | ✓ |
| Side-by-side before/after | Split grid into two columns for visual comparison | |
| Takeover with undo | Proposed plan replaces grid entirely as preview | |

**User's choice:** Overlay with distinct styling
**Notes:** None — straightforward selection.

### Q2: How does partial-accept work?

| Option | Description | Selected |
|--------|-------------|----------|
| Per-block accept/reject buttons | Each block has accept (✓) and reject (✗) buttons | ✓ |
| Drag-in/drag-out | Drag blocks off grid to reject, approve remaining | |
| Approve-all with individual dismissal | Bulk approve + individual dismiss before | |

**User's choice:** "1 plus have an approve all somewhere" — per-block buttons as primary, plus bulk Approve All action.
**Notes:** Hybrid approach combining individual control with convenience bulk action.

### Q3: Where should per-block reasoning appear?

| Option | Description | Selected |
|--------|-------------|----------|
| Tooltip/popover on hover | Reasoning in popover on hover | |
| Inline below each block | Small label directly below each block | |
| Companion rail summary | All reasoning listed in right companion rail | ✓ |

**User's choice:** Companion rail summary
**Notes:** Keeps grid clean, reasoning scannable as a list. Tapping block highlights its reasoning.

### Q4: Are approved blocks immediately editable?

| Option | Description | Selected |
|--------|-------------|----------|
| Immediately editable | Become regular blocks, full drag/resize/delete | ✓ |
| Locked briefly with undo window | 5-10s lock with undo toast | |

**User's choice:** Immediately editable
**Notes:** No special treatment post-approval.

---

## Validator Rules + Retry Flow

### Q1: What does the validator check?

| Option | Description | Selected |
|--------|-------------|----------|
| Hard constraints only | Overlap GCal, overlap blocks, day boundaries, daily hard Guidelines | ✓ |
| Hard + soft with warning pass | Two passes: hard (reject) and soft (annotate) | |
| Everything hard | Any guideline violation triggers retry | |

**User's choice:** Hard constraints only, but with awareness that parallel tasks (same slot) are allowed.
**Notes:** "Bear in mind tasks can be run in parallel. Eg: Fixing 2 bugs at once." Validator must not flag overlap when blocks are bundled as parallel tasks in a single slot.

### Q2: What does the user see on failure after retries?

| Option | Description | Selected |
|--------|-------------|----------|
| Error banner + specific violations | Persistent card with specific violation details + actionable guidance | ✓ |
| Error banner + try-again only | Simple error message | |
| Partial plan + warnings | Show passing blocks as partial proposal | |

**User's choice:** Option 1 but "show violations somewhere which is not a toast or some ephemeral thing"
**Notes:** Must be a persistent error card on the planner page, not a disappearing notification.

### Q3: Should the user see retry attempts?

| Option | Description | Selected |
|--------|-------------|----------|
| Single loading state, final result only | Retries happen silently | ✓ |
| Progress with attempt visibility | Show "attempt 1 of 3" | |

**User's choice:** Single loading state, final result only
**Notes:** None.

### Q4: Should validator check for skipped urgent tasks?

| Option | Description | Selected |
|--------|-------------|----------|
| Warn on skipped urgent tasks | Warning (not hard fail) if P1/due-today tasks skipped | |
| LLM judgment only | LLM decides what to schedule; no validator check on coverage | ✓ |
| Hard fail on skipped P1 due-today | Validator fails if P1 due-today tasks not placed | |

**User's choice:** "2 but LLM judgement should be clearly visible. Also if user is editing AI plan provide for accepting reasons for change. At a later stage we can use this data to plan better."
**Notes:** Reasoning must be visible for every decision (including skipped tasks). Optional change-reason capture when user rejects/modifies for future prompt improvement.

---

## LLM Prompt Context Strategy

### Q1: How much cross-domain context?

| Option | Description | Selected |
|--------|-------------|----------|
| Full grounding | Tasks + GCal + Guidelines + sleep + wellbeing + goals + feedback | ✓ |
| Core only, extras opt-in | Tasks + GCal + Guidelines mandatory; others toggleable | |
| Core only, no cross-domain | Tasks + GCal + Guidelines only | |

**User's choice:** Full grounding, but wanted to discuss tradeoffs of sleep/wellbeing data.
**Notes:** Extended discussion about pros/cons of each cross-domain signal. Conclusion: include all when data exists, omit sections cleanly when missing.

### Q2: How to handle missing cross-domain data?

| Option | Description | Selected |
|--------|-------------|----------|
| Include when available, omit silently | Conditional sections; no empty placeholders | ✓ |
| Always include all sections with fallback text | Every section present; missing gets "No data available" | |

**User's choice:** Include when available, omit silently
**Notes:** None.

### Q3: Include past plan feedback?

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, last 7 days of feedback | Compact summary of recent accept/reject/modify actions with reasons | ✓ |
| Yes, but summarized weekly pattern | Aggregate into stable preference patterns | |
| Not in v2.0a | Collect feedback but don't feed back into prompt yet | |

**User's choice:** Yes, last 7 days of feedback
**Notes:** None.

### Q4: How should LLM handle behind-pace weekly budgets?

| Option | Description | Selected |
|--------|-------------|----------|
| Note pace + suggest catch-up if room exists | LLM uses judgment; suggest extra if room, don't force if overloaded | ✓ |
| Hard catch-up distribution | Computed daily minimum the LLM must hit | |
| Note only, no catch-up pressure | Pace info purely informational | |

**User's choice:** Note pace + suggest catch-up if room exists
**Notes:** None.

---

## Plan-my-day Trigger + State Lifecycle

### Q1: What happens to existing manual blocks when AI plans?

| Option | Description | Selected |
|--------|-------------|----------|
| AI plans around them | Manual blocks treated as fixed constraints | |
| AI can suggest moving them | Existing manual blocks appear in proposal; AI can suggest changes | ✓ |
| Wipe and replan entirely | AI ignores existing manual blocks | |

**User's choice:** AI can suggest moving them
**Notes:** AI has full authority to rethink the day holistically, including manual blocks. GCal events remain truly immovable.

### Q2: Can user re-run Plan my day?

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, unlimited re-runs | Each run reads current state, generates fresh proposal | ✓ |
| Yes, but with confirmation | Confirm before discarding pending proposal | |
| Once per day | One generation per day | |

**User's choice:** Yes, unlimited re-runs
**Notes:** None.

### Q3: Where does proposal state live?

| Option | Description | Selected |
|--------|-------------|----------|
| Frontend-only (React state) | Lost on refresh | |
| Backend ephemeral store | New table, survives across devices | |
| localStorage fallback | Survives refresh within same browser | ✓ |

**User's choice:** localStorage fallback
**Notes:** None.

### Q4: Where should "Plan my day" button live?

| Option | Description | Selected |
|--------|-------------|----------|
| Top of companion rail | Primary CTA above unscheduled tasks | ✓ |
| Header bar / toolbar | Near day-strip navigation | |
| Empty state CTA initially, then rail | Large CTA for new users, rail for returning | |

**User's choice:** Top of companion rail
**Notes:** None.

---

## Claude's Discretion

- Exact LLM prompt template wording and section ordering
- Temperature setting for plan generation
- Validator error message shape and categorization
- Whether validator runs as pure function or async
- Proposed block styling specifics (verify with paper.design)
- Companion rail reasoning list scroll/highlight behavior
- localStorage key naming and TTL/cleanup
- "Approve All" button placement (rail vs floating)
- Feedback audit log entry shape (action_type naming, output_data structure)

## Deferred Ideas

- Multi-model A/B testing for plan quality comparison (indefinite)
- User-adjustable "planning aggressiveness" slider (indefinite)
- Pattern-based personalization summary replacing raw 7-day feed (v2.0b)
- Auto-cron 7am plan-proposal (v2.0b)
- Weekly hard-enforcement in validator (v2.0b)
