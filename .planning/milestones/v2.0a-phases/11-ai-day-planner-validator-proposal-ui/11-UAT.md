---
status: diagnosed
phase: 11-ai-day-planner-validator-proposal-ui
source: [11-01-SUMMARY.md, 11-02-SUMMARY.md, 11-03-SUMMARY.md, 11-04-SUMMARY.md]
started: 2026-05-26T20:30:00Z
updated: 2026-05-26T20:45:00Z
---

## Current Test

[testing complete]

## Tests

### 1. Plan My Day Button
expected: On the Planner page, a gold "Plan my day" button is visible in the right rail. Clicking it triggers AI plan generation — a loading overlay appears with a spinner.
result: pass

### 2. Proposed Blocks on Grid
expected: After generation completes, proposed time blocks appear on the time grid with a striped gold gradient background and an AI badge. They are visually distinct from existing committed blocks.
result: pass

### 3. Accept/Reject Individual Block
expected: Hovering over a proposed block reveals accept (checkmark) and reject (X) circular buttons. Clicking accept converts it to a committed time block on the grid. Clicking reject removes it.
result: pass

### 4. Bulk Approve Bar
expected: When proposed blocks exist, a sticky bar appears at the top showing "N blocks proposed" with a counter pill, plus "Approve All" and "Reject All" buttons. Approve All commits all remaining proposed blocks. Reject All removes them.
result: issue
reported: "Having untitled blocks is a no go right. Don't really know what it's for"
severity: major

### 5. Feedback Modal on Reject
expected: When rejecting a block, a modal appears asking "Why did you reject this?" with a text input. Pressing Escape or clicking "Skip" dismisses without requiring input. Clicking "Send" submits the reason.
result: pass

### 6. Strategy Card in Reasoning Rail
expected: When a proposal is active, the reasoning rail shows a gold-tinted strategy card at the top with the AI's plan summary text (e.g., how it decided to schedule the day).
result: pass

### 7. Reasoning Timeline
expected: Below the strategy card, a vertical timeline shows one entry per proposed block with an 8px gold dot, the block's title, and the AI's reasoning for scheduling it at that time.
result: pass

### 8. Bidirectional Highlight
expected: Hovering a proposed block on the grid highlights the corresponding timeline entry in the reasoning rail. Hovering a timeline entry in the rail highlights the corresponding block on the grid.
result: pass

### 9. Skipped Tasks Section
expected: If the AI skipped any tasks, a "Not scheduled" section appears in the reasoning rail listing each skipped task with its reasoning for being excluded.
result: pass

### 10. Guidelines Projection
expected: The reasoning rail shows an "if-accepted" guidelines progress projection — progress bars showing how accepting the proposed blocks would affect time budget compliance for each guideline category.
result: pass

### 11. Replan Button State
expected: After a proposal is generated, the gold button changes to an outline "Replan" button. Clicking it triggers a new generation (replacing the current proposal).
result: pass

### 12. Error Card on Generation Failure
expected: If AI generation fails (e.g., validator violations after retries), a persistent error card appears with a red left border showing violation details and a "Try again" button. The error card disappears when a new generation starts.
result: pass

## Summary

total: 12
passed: 11
issues: 1
pending: 0
skipped: 0
blocked: 0

## Gaps

- truth: "Proposed blocks display with task title so user knows what each block is for"
  status: failed
  reason: "User reported: Having untitled blocks is a no go right. Don't really know what it's for"
  severity: major
  test: 4
  root_cause: "ProposedBlock has no title field at any layer. Backend schema, LLM prompt, and frontend type all lack title. getBlockTitle() in ProposedBlock.tsx falls back to generic 'Task block' label. Task titles exist in dayPlan.unscheduled_tasks but aren't threaded to ProposedBlock."
  artifacts:
    - path: "frontend/src/components/ProposedBlock.tsx"
      issue: "getBlockTitle() returns generic 'Task block' — no task title resolution"
    - path: "frontend/src/types/api.ts"
      issue: "ProposedBlock interface missing title field"
    - path: "frontend/src/components/TimeGrid.tsx"
      issue: "Does not pass task data to ProposedBlock for title resolution"
  missing:
    - "Thread task titles from dayPlan through TimeGrid to ProposedBlock"
    - "Resolve block.task_ids to actual task names in getBlockTitle()"
  debug_session: ".planning/debug/proposed-block-no-title.md"
