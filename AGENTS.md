## Learned User Preferences
- Prefers compact Google Calendar-style popovers for editing daily planner slots.
- Wants planner slot names to be explicit required slot data, not inherited from attached tasks.
- Prefers meaningful generated planner slot titles based on work type, goal context, or grouped tasks instead of generic or empty titles.
- Expects daily planner editing to include time/duration, attached tasks, notes, and effort category.

## Rules
- Automatically use the repo-local `feature-delivery` workflow for every enhancement idea or non-production feature request. It owns the idea-to-CI sequence; preserve its user approval gates and cost-aware subagent routing.
- Always run linters before committing: `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`. Fix any errors before proceeding with the commit.
- Frontend UI must be built from the design system in `frontend/src/ui` (see `frontend/src/ui/README.md`). Never use Tailwind's default palette, raw hex/rgba in `className`, arbitrary type sizes (`text-[11px]`), or off-system radius/shadow — `npm run lint` enforces this locally via `design-system/no-off-system-utilities`. Reference the primitives at `/design-system` in dev.
- Always use the `/production-debug` skill when investigating or debugging production issues. Do not attempt to guess the root cause from local code alone — pull production logs and inspect live data first.

## Learned Workspace Facts
- Daily planner slots should support manual creation from the grid, including focus, personal, break, and task slots with optional linked tasks.
- Planner calendar interactions should follow the existing warm Jarvis frontend styling.
- The planner time grid uses 48px per 30-minute row; 15-minute blocks render at 24px and should not be visually clamped to 30 minutes.
- Committed daily-plan blocks use existing slot create, update, and delete endpoints separately from AI proposal accept/reject flow.
- Recurring slots are a `slot_series` with per-occurrence exceptions (`this` / `following` / `all`); occurrences are ordinary `time_blocks` materialized lazily. Recurring slots don't link tasks in v1.
- Slot completion is witness-first: a gold filled state plus one witness line, with momentum only on Progress. No streaks, points, currency, or red/amber absences.
- A Pane may mount its own `DndContext`; the day-calendar Pane supports move/resize. This supersedes the old "DnD is Workspace-only" rule.
- Frontend and CI run on Node 24 (`.nvmrc`, `Dockerfile`, `package.json` engines, and the GitHub Actions majors).

## Agent skills

### Issue tracker

Issues live as GitHub issues in this repo, driven by the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical triage roles map to same-named labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `CONTEXT.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
