---
name: feature-delivery
description: "Use automatically for every Jarvis enhancement idea, feature request, or non-production product change. Challenge the idea, create and iterate a warm Jarvis visual, write product and backend designs, review intent, implement, browser-test, push, and monitor CI and deploys."
---

# Feature Delivery

Run this workflow by default when the user proposes an enhancement. Do not use it for a one-line factual question, a production incident (use `production-debug`), or a user request limited to diagnosis/review.

## 1. Shape the idea

Read the relevant feature, contracts, existing screens, `AGENTS.md`, and `docs/superpowers/project/PROJECT.md`. Ask one focused question at a time. Identify missing user value, bad assumptions, scope creep, alternatives, and success criteria. Offer 2-3 approaches and recommend the smallest one that meets the intent.

Do not implement until the user approves the proposed design.

## 2. Make it visible

Use `docs/superpowers/specs/2026-04-29-ui-design-system.md` and the closest shipped screen as the visual source of truth. Create `docs/superpowers/mockups/YYYY-MM-DD-<feature>-mockup.html` for every enhancement: a warm UI mockup for user-facing work, or a warm flow/data diagram for backend-only work. Reuse the documented colors, type, spacing, borders, and card language; do not introduce a competing design system.

Iterate on the mockup and the reasoning with the user until approved.

## 3. Specify and review

Write `docs/superpowers/specs/YYYY-MM-DD-<feature>-design.md`. Include product intent, user flow, non-goals, API/data/migration changes, validation and error handling, and acceptance criteria. Write `docs/superpowers/plans/YYYY-MM-DD-<feature>.md` with exact files, dependencies, tests, browser checks, and commit boundaries.

Review the mockup, spec, and plan against the original intent and existing contracts. Fix ambiguities before implementation. Request a final go-ahead when approval has not already covered the implementation and release.

## 4. Deliver

Implement the approved minimum. Reuse existing components and service boundaries. Keep domain reads/writes scoped by `user_id`, preserve review-before-save for AI-derived records, and do not change API contracts while doing visual-only work.

Run focused tests while working, then the relevant full checks. For browser-facing changes, use the local browser workflow: start at `/login` with the test credentials in `.env.test.local`, test the changed route plus an adjacent route, console/network errors, empty and populated states, and desktop/mobile layouts. Use `localhost:5173` if `127.0.0.1:5173` does not bind.

Before every commit, run:

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
```

Also run the affected backend/frontend tests, typecheck, and build when relevant. Commit only scoped files, push the approved branch, inspect the new push CI run, then monitor its deploy run. Diagnose and fix failures from current logs; report separately which checks, browser flows, CI, and deploy have actually passed.

## Cost-aware routing

Do not create a router agent. Route work directly and avoid agents unless parallel work materially shortens a bounded task.

| Work | Spawn policy |
| --- | --- |
| Simple inspection, one file, command verification | Work locally or one `gpt-5.6-terra` agent at `low`. |
| Independent code/test or design/research tracks | Up to two `gpt-5.6-terra` agents at `medium`, each with explicit file ownership. |
| Cross-domain regression, migration, security, or repeated evidence-backed failure | One `gpt-5.6-terra` agent at `high`; use `xhigh` only when the evidence cannot be resolved at `high`. |

Never select Sol or ultra without the user's explicit override. Do not duplicate scouting, repeatedly poll unchanged state, or launch agents for work that takes less time to do locally. Subagents receive the same policy and must preserve unrelated work.
