# Weekday work-priority design

## Intent

Make the existing weekday guideline, “Focus for 4 hours on work,” reliable during AI day-plan generation and prefer work tasks on weekdays. Preserve the existing soft-guideline experience: an infeasible target produces an explicit warning, never a rejected plan.

## User flow

On Monday–Friday, the planner extracts the target duration from each active generic guideline matching `N hours on work` or `N minutes on work`, and treats it as the first scheduling objective: enough work time is reserved before ordinary personal work. Personal tasks remain eligible ahead of work only when priority is 1 or they are due/overdue. The planner then deterministically measures proposed `life_area=work` minutes against the parsed target. If short, it gets one corrective retry with the measured shortfall; only the still-short final proposal shows a soft warning.

## Non-goals

No new guideline type, migration, settings screen, hard enforcement, or attempt to infer importance from a task title. “Very important” maps to the existing priority-1 signal (plus due/overdue commitments).

## Contracts and validation

Keep guideline storage text-first. Add a narrow parser for active generic text of the form `N hours on work`/`N minutes on work`, and a pure validation helper that sums proposed work minutes. There is no fixed duration in code; the user’s existing `MTWTF--` rule is parsed as 4 hours today, and future edits are read on the next plan generation. The prompt supplies the parsed target and weekday ordering; a measured shortfall asks the existing retry loop to add work time while preserving calendar and hard constraints. The final unresolved shortfall creates `SoftWarning` without rejecting the plan.

## Acceptance criteria

- The planner is explicitly asked to meet each active work-duration target before ordinary personal work on weekdays.
- A short proposal receives one corrective retry containing the exact missing duration; it warns only if the final proposal remains under its parsed target.
- Proposed work minutes include every block with `life_area="work"`, regardless of effort category.
- On weekdays, ordinary work tasks rank before ordinary personal tasks; priority-1 and due/overdue personal tasks retain precedence.
- Weekends retain the current neutral ordering.
- Existing non-work generic guidelines retain LLM evaluation.
