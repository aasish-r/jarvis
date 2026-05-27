# Phase 07 Plan 03: Paper MCP Conformance Audit + Final UAT

> **STATUS: ARCHIVED — completed 2026-05-22**
> Do NOT execute. Preserved as historical reference.

**Spec:** [../specs/2026-05-22-phase-07-guidelines-domain.md](../specs/2026-05-22-phase-07-guidelines-domain.md)

---

## Original Plan

---
phase: 07-guidelines-domain
plan: 03
type: execute
wave: 3
depends_on:
  - 07-02
files_modified:
  - .planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md
autonomous: false
requirements:
  - GUIDE-06
must_haves:
  truths:
    - "Each of the six surfaces enumerated in CONTEXT D-18 has been verified against paper.design tokens via Paper MCP and the result recorded in 07-PAPER-MCP-VERIFICATION.md"
    - "Verification covers: (1) /guidelines page full state, (2) /guidelines page empty state, (3) Time-budget card with dow chips + soft/hard pill + overflow, (4) Rule card with the same, (5) Create/Edit modal time-budget mode, (6) Create/Edit modal rule mode (D-18)"
    - "All token deviations from UI-SPEC §Color, §Typography, §Spacing are either reconciled (code patched) or accepted with explicit rationale in the verification document"
    - "Final UAT pass on a real browser confirms every Roadmap success criterion (1..5) is met before the BLOCKING checkpoint resolves"
  artifacts:
    - path: .planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md
      provides: "Paper MCP token-conformance audit for all 6 surfaces (D-18) + final UAT log"
      contains: "Surface 1"
  key_links:
    - from: .planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md
      to: .planning/phases/07-guidelines-domain/07-UI-SPEC.md
      via: "verification document references UI-SPEC tokens line-by-line for each surface"
      pattern: "UI-SPEC §Color|UI-SPEC §Typography|UI-SPEC §Spacing"
---

<objective>
Close GUIDE-06 (Roadmap success criterion #5: "Guidelines management UI is verified against paper.design tokens via Paper MCP before code lands"). Plan 02 already used the locked tokens from UI-SPEC, but this plan executes the explicit Paper MCP design-conformance pass on each of the six surfaces enumerated in CONTEXT D-18 and records the audit in `07-PAPER-MCP-VERIFICATION.md`.

This plan is **non-autonomous** because the Paper MCP pass is a design review with a blocking human checkpoint at the end. It also doubles as the Phase 7 final UAT — the user walks through each Roadmap success criterion in a real browser before signing off.

Output:
- `07-PAPER-MCP-VERIFICATION.md` — per-surface audit with Paper MCP findings + reconciliation actions
- Patches (if any) to Plan 02 components that bring tokens into compliance
- A final BLOCKING human-verify checkpoint covering Roadmap success criteria 1..5 in browser
</objective>

<execution_context>
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/workflows/execute-plan.md
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@.planning/ROADMAP.md
@.planning/phases/07-guidelines-domain/07-CONTEXT.md
@.planning/phases/07-guidelines-domain/07-UI-SPEC.md
@.planning/phases/07-guidelines-domain/07-01-SUMMARY.md
@.planning/phases/07-guidelines-domain/07-02-SUMMARY.md
@.claude/skills/sketch-findings-jarvis/SKILL.md
@frontend/src/index.css

# Implemented surfaces (subjects of the audit)
@frontend/src/pages/Guidelines.tsx
@frontend/src/components/GuidelineCard.tsx
@frontend/src/components/GuidelineModal.tsx
@frontend/src/components/DowChipPicker.tsx
</context>

<tasks>

<task type="auto">
  <name>Task 1: Paper MCP token-conformance audit on all 6 surfaces (D-18)</name>
  <files>.planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md</files>
  <read_first>
    .planning/phases/07-guidelines-domain/07-UI-SPEC.md,
    .planning/phases/07-guidelines-domain/07-CONTEXT.md,
    frontend/src/index.css,
    frontend/src/pages/Guidelines.tsx,
    frontend/src/components/GuidelineCard.tsx,
    frontend/src/components/GuidelineModal.tsx,
    frontend/src/components/DowChipPicker.tsx
  </read_first>
  <action>
    Per the MCP server instructions for `paper-desktop`, this task MUST start by calling `get_guide({ topic: "paper-mcp-instructions" })` once to load the full Paper MCP guide, then call `get_basic_info` and (if relevant) `get_font_family_info` before any typographic comparison.

    Then audit each of the six surfaces enumerated in CONTEXT D-18 against UI-SPEC §Color / §Typography / §Spacing tokens (which themselves derive from `frontend/src/index.css` `@theme` tokens):

    1. `/guidelines` page — full state (both kinds populated)
    2. `/guidelines` page — empty state (single CTA card)
    3. Time-budget card (with dow chips, soft/hard pill, overflow menu, kind tag)
    4. Rule card (with dow chips, soft/hard pill, overflow menu, kind tag)
    5. Create/Edit modal — Time Budget mode (category select, period tabs, target+suffix, dow input, hard toggle)
    6. Create/Edit modal — Rule mode (rule-type tabs, adaptive time inputs, dow input, hard toggle)

    Note: per UI-SPEC §"Source Map (where each decision came from)" the sketch-findings artifacts under `.claude/skills/sketch-findings-jarvis/sources/` are explicitly described as "the design-system pass output for D-18 surfaces 1–6; no further Paper MCP work required before code (sketches are pre-validated artifacts)". This means the Paper MCP pass for Phase 7 may consist of: (a) confirming the implementation matches the validated sketch tokens via screenshots and Tailwind class inspection, OR (b) using the Paper MCP to render the implemented surfaces against `paper.design` design system if the user has one set up. **Choose path (a) by default** — the sketches are the canonical design contract per the SKILL — and use Paper MCP only to (i) load the guide and basic info, (ii) optionally generate a comparison artboard if the user wants one.

    For each surface, in `07-PAPER-MCP-VERIFICATION.md`, record:
    - **Surface name** (heading)
    - **Tokens audited** — color (background, text, accent), typography (size + weight + family + line-height), spacing (padding, gap, radius), state-specific (hover, focus, hard variant)
    - **Implementation source** — exact file:line of the implementation in `frontend/src/...`
    - **Status** — `PASS` (matches UI-SPEC verbatim), `DEVIATION-RECONCILED` (mismatch found and patched), `DEVIATION-ACCEPTED` (mismatch left in place with rationale)
    - **Notes** — any token name change suggestions for the design-system roadmap

    Document file structure: top-level title `# Phase 7 — Paper MCP Verification (GUIDE-06, CONTEXT D-18)` with `**Audited:**`, `**Auditor:**`, `**Result:**` lines; then six `## Surface N — {name}` sections; then `## Reconciliation log` table with columns Surface / Token / Before / After / Reason; then `## Sign-off` checklist with two items (all 6 D-18 surfaces audited; Roadmap success criterion #5 satisfied).

    If any surface FAILs because Plan 02 used a non-UI-SPEC token (e.g. `text-text-primary` where `text-text-muted` was specified), patch the offending component file and re-run `cd frontend && npm run build && npm run lint` to confirm the fix lands cleanly. Record the patch in the "Reconciliation log" table.

    Also verify that the implementation honors UI-SPEC §"Accent-gold reserved for" exhaustive list (1..7) and §"Accent-red reserved for" exhaustive list (1..5) — i.e. these accents do NOT appear elsewhere on the new surfaces.
  </action>
  <verify>
    <automated>test -f .planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md &amp;&amp; [ "$(grep -c '^## Surface ' .planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md)" -ge 6 ] &amp;&amp; cd frontend &amp;&amp; npm run build &amp;&amp; cd ../backend &amp;&amp; .venv/bin/pytest tests/domains/test_guidelines.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `07-PAPER-MCP-VERIFICATION.md` exists with at least 6 `## Surface ` headings.
    - Every surface has a status (PASS / DEVIATION-RECONCILED / DEVIATION-ACCEPTED).
    - All reconciliations committed; build + lint + Plan 01 backend tests still pass.
  </acceptance_criteria>
  <done>
    All 6 surfaces audited; deviations reconciled or accepted with rationale; build + tests green.
  </done>
</task>

<task type="checkpoint:human-verify" gate="blocking">
  <name>Task 2: BLOCKING — Final UAT against Roadmap success criteria 1..5</name>
  <files>(none — human verification of the full Phase 7 deliverable)</files>
  <what-built>
    Plan 01 backend (Guidelines domain + migration + tests) + Plan 02 frontend (Guidelines page + modal + card + dow picker + hook + tests) + Plan 03 Task 1 (Paper MCP audit recorded in 07-PAPER-MCP-VERIFICATION.md). All five Roadmap success criteria are now testable in a real browser.
  </what-built>
  <action>
    Walk through each Roadmap success criterion (1..5) in the running stack. Each step below is a discrete verification with an expected outcome. If any step fails, the executor returns to the responsible plan task to fix and re-runs this UAT.
  </action>
  <how-to-verify>
    1. Start the stack: `make dev` (backend on `:8000`, frontend on `:5173`). Wait until both report ready.
    2. Log in (use the local dev account) and visit `http://localhost:5173/guidelines`.
    3. **Roadmap success criterion #1 (GUIDE-01):** Click `+ New guideline` → `Time budget`. Pick category `Deep work`, target `4 hours per day`, period `Daily`, dow shortcut `Weekdays`, leave hard toggle off. Click `Add guideline`. Confirm a card appears in the list reading `Deep work — 4h / day` and `Daily budget · applies weekdays`.
    4. **Roadmap success criterion #2 (GUIDE-02):** Click `+ New guideline` → `Rule`. Pick `No meetings before`, time `10:00`, dow `Weekdays`. Save. Confirm a card reading `No meetings before 10:00` and `Scheduling rule · applies weekdays`.
    5. **Roadmap success criterion #3 (GUIDE-03):** On either card, click the `soft` pill. Confirm it flips to `hard` immediately, the card sprouts the 3px accent-red left border, and on a hard refresh the change persists. Click again to flip back.
    6. **Roadmap success criterion #4 (GUIDE-04):**
       - Click any card to open in edit mode. Change the target value, click `Save changes`, confirm the updated value renders.
       - Click the `⋯` overflow on a card → `Archive` → confirm the prompt → confirm the card disappears from the list. On hard refresh, confirm the card stays gone.
    7. **Roadmap success criterion #5 (GUIDE-06):** Open `.planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md` and confirm all 6 D-18 surfaces are audited with status PASS or DEVIATION-RECONCILED.
    8. Smoke-test validation paths:
       - Open the modal kind=Rule, pick `Protect block`, set start=`11:00`, end=`09:00`, click Save. Confirm inline error `End time must be after start time.` appears.
       - Open kind=Time budget, set target=`0`, Save. Confirm `Set a target greater than 0.`
       - Open kind=Time budget, click every dow chip off (or pick a shortcut then click them off), Save. Confirm `Pick at least one day.`
    9. Smoke-test the empty state: in another browser tab use the API to archive every guideline (`curl -X DELETE`-each via the test user's JWT), then refresh `/guidelines` and confirm the dashed empty-state CTA card appears with `+ Add a budget` and `+ Add a rule` buttons.

    Resume only after every step above passes. Reply `approved` to ship the phase.
  </how-to-verify>
  <verify>(blocking human checkpoint — see how-to-verify steps above)</verify>
  <acceptance_criteria>
    - All 5 Roadmap success criteria for Phase 7 verified live in a browser.
    - All 4 validation smoke-tests show the expected inline error copy from UI-SPEC.
    - Empty-state CTA card renders correctly with the dashed `bg-bg-edit` style.
  </acceptance_criteria>
  <done>
    User replies `approved`. Phase 7 ships.
  </done>
  <resume-signal>
    Type `approved` to mark Phase 7 complete, or describe any defects (referencing the Roadmap criterion + step number) and the executor will return to the corresponding plan task to fix.
  </resume-signal>
</task>

</tasks>

<verification>
1. `.planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md` exists with 6 `## Surface ` sections + Sign-off block.
2. `cd frontend && npm run build && npm run lint` clean (no regressions from any Plan 03 reconciliation patches).
3. `cd backend && .venv/bin/pytest tests/domains/test_guidelines.py -x -q` clean (no backend regressions).
4. Final BLOCKING human-verify: all 5 Roadmap success criteria for Phase 7 verified live.
</verification>

<success_criteria>
- All 6 surfaces enumerated in CONTEXT D-18 audited against UI-SPEC tokens (which derive from validated sketches per SKILL).
- Any deviations reconciled or explicitly accepted with rationale.
- Phase 7 Roadmap success criteria 1..5 demonstrably satisfied in a real browser.
- `accent-gold` and `accent-red` token usage on the new surfaces matches UI-SPEC §Color reserved-for lists exactly.
</success_criteria>

<output>
Create `.planning/phases/07-guidelines-domain/07-03-SUMMARY.md` after the BLOCKING checkpoint resolves.
</output>


---

## Execution Summary

---
phase: 07-guidelines-domain
plan: 03
subsystem: ui
tags: [paper-mcp, design-tokens, tailwind, design-review, uat]

# Dependency graph
requires:
  - phase: 07-guidelines-domain (plan 02)
    provides: implemented /guidelines page, GuidelineCard, GuidelineModal, DowChipPicker
provides:
  - Paper MCP token-conformance audit on all 6 D-18 surfaces
  - Reconciliation of kind-tabs accent-gold deviation in GuidelineModal
  - Final UAT sign-off across Roadmap success criteria 1..5 (live browser)
affects:
  - future frontend phases that style cards / modals against UI-SPEC tokens
  - design-system roadmap (token-name change suggestions captured in audit)

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Paper MCP audit path (a): validate implementation against pre-validated sketch tokens; reserve full Paper MCP rendering for cases where no sketch baseline exists"

key-files:
  created:
    - .planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md
  modified:
    - frontend/src/components/GuidelineModal.tsx

key-decisions:
  - "Audit path (a) — implementation-vs-sketch token cross-check — is canonical for surfaces whose sketches are validated artifacts under .claude/skills/sketch-findings-jarvis/sources/"
  - "Kind-tabs deviation reconciled by wrapping three tab groups (top kind, period, rule-type) in bg-bg-chip rounded-full p-1 inline-flex clusters per sketch forms.md §kind-tabs (single atomic patch)"
  - "Seven minor surface deviations explicitly accepted with rationale (backdrop, empty-state radius, soft-pill hover, dow shortcut hover, validation accents x2, modal split-form layout); none break the UI-SPEC contract"
  - "accent-gold and accent-red usage on the new surfaces matches the UI-SPEC §Color reserved-for lists; documented acceptable extensions"

patterns-established:
  - "Paper MCP audit document structure: per-surface heading, Tokens audited / Implementation source / Status / Notes block, plus a Reconciliation log table and a Sign-off checklist"
  - "Reconciliation patches are atomic (one component per fix commit), separate from the audit-document commit"

requirements-completed:
  - GUIDE-06

# Metrics
duration: ~10min
completed: 2026-05-22
---

# Phase 7 — Plan 03 Summary

**Paper MCP token audit on all 6 D-18 surfaces (1 deviation reconciled, 7 accepted with rationale), final UAT signed off live in browser across Roadmap success criteria 1..5**

## Performance

- **Duration:** ~10 min (audit + reconciliation patch + checkpoint resolution)
- **Completed:** 2026-05-22
- **Tasks:** 2 (audit + blocking human-verify)
- **Files modified:** 2

## Accomplishments

- Paper MCP token-conformance audit recorded in `07-PAPER-MCP-VERIFICATION.md` covering all 6 D-18 surfaces with explicit PASS / DEVIATION-RECONCILED / DEVIATION-ACCEPTED status
- Kind-tabs accent-gold deviation reconciled in `GuidelineModal` (top kind tabs, period tabs, rule-type tabs) — single atomic patch
- Live UAT pass in browser confirming GUIDE-01 through GUIDE-04 plus GUIDE-06; phase shipped on user `approved` reply
- accent-gold + accent-red conformance verified against UI-SPEC §Color reserved-for lists

## Task Commits

1. **Task 1: Reconciliation patch (kind-tabs accent-gold)** — `24fb476` (fix)
2. **Task 1: Audit document** — `ff7153f` (docs)
3. **Worktree merge** — `48e88e4` (chore)
4. **Task 2: BLOCKING human-verify checkpoint** — resolved via user `approved` reply (no code commit)

## Files Created/Modified

- `.planning/phases/07-guidelines-domain/07-PAPER-MCP-VERIFICATION.md` — 6 `## Surface` sections + Reconciliation log + Sign-off
- `frontend/src/components/GuidelineModal.tsx` — `pillBase` / `pillIdle` / `pillActive` constants rewritten and three tab groups wrapped in `bg-bg-chip rounded-full p-1 inline-flex` clusters

## Decisions Made

- Audit path (a) over (b) per `07-03-PLAN.md` action spec: sketches are the canonical pre-validated contract per `.claude/skills/sketch-findings-jarvis` SKILL; Paper MCP used only for guide load + basic info, not for re-rendering surfaces against an external design system

## Deviations from Plan

None — Task 1 executed exactly as written; Task 2 resolved on first UAT pass with no defects reported.

## Issues Encountered

None.

## Next Phase Readiness

- Phase 7 ships clean — Guidelines domain is end-to-end (backend, frontend, design-conformant)
- Phase 8 (Google Calendar OAuth read-only) is unblocked; plans 08-01..08-03 already exist on disk
- Reserved consumer contract `list_guidelines(db, user_id, status='active')` is locked and ready for Phase 9/10/11 scheduling consumers

---
*Phase: 07-guidelines-domain*
*Completed: 2026-05-22*
