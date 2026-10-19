---
name: feature-delivery
description: "Use automatically for every Jarvis enhancement idea, feature request, or non-production product change. This repo's main flow: sharpen the idea, make it visible, specify and split, implement test-first, review, verify in the browser, then push and monitor CI and deploy."
---

# Feature Delivery

This repo's main flow. It is a thin overlay on the mattpocock skills: each step delegates to a named skill and adds only the Jarvis-specific deltas. Run `/ask-matt` to see how it relates to the other skills.

Do not use this for a one-line factual question, a production incident (`/production-debug`), or a request limited to diagnosis/review. Hand off instead of forcing the flow: a foggy effort too big for one session → `/wayfinder`; a bug → `/diagnosing-bugs`; a design question you can't settle on paper → `/prototype`.

## 1. Sharpen the idea — `/grill-with-docs`

Run the interview one focused question at a time, and let it record vocabulary and decisions in `GLOSSARY.md` and `docs/adr/`. Jarvis deltas: read `docs/product/project/PROJECT.md`, the owning `backend/app/domains/<domain>/README.md`, and the contracts you'll touch. Identify missing user value, bad assumptions, scope creep, alternatives, and success criteria. Offer 2–3 approaches and recommend the smallest that meets the intent.

Do not implement until the user approves the design.

## 2. Make it visible

For user-facing work, build a warm mockup under `.scratch/<slug>/` and iterate with the user until approved. It is a decision aid, not a committed artifact — discard it once the decision is made. Reuse the shipped design system (`frontend/src/ui`, see its `README.md`) and never introduce a competing one. For backend-only work, a warm flow or data diagram in the issue is enough. Use `/prototype` when the question needs runnable code to answer.

## 3. Specify and split — `/to-spec` → `/to-tickets`

Publish the spec to the issue tracker with `/to-spec`: product intent, user flow, non-goals, API/data/migration changes, validation and error handling, acceptance criteria. Split it into tracer-bullet tickets with `/to-tickets`, each declaring its blocking edges. Requirements are point-in-time and live on the issue, not as dated repo docs.

## 4. Implement — `/implement` (drives `/tdd`)

Build each ticket test-first, blockers first, `/clear`ing context between tickets. Reuse existing components and service boundaries. Keep domain reads/writes scoped by `user_id`, preserve review-before-save for AI-derived records, and do not change API contracts while doing visual-only work. When behavior changes, update the owning `backend/app/domains/<domain>/README.md`.

## 5. Review — `/code-review`

Run the two-axis review (Standards + Spec) of the diff before committing.

## 6. Verify and ship

Before every commit, run:

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
```

For browser-facing changes, use the local browser workflow: start at `/login` with the test credentials in `.env.test.local`, test the changed route plus an adjacent route, console/network errors, empty and populated states, and desktop/mobile layouts. Use `localhost:5173` if `127.0.0.1:5173` does not bind.

Run the affected backend/frontend tests, typecheck, and build when relevant. Commit only scoped files, push the approved branch, inspect the new push CI run, then monitor its deploy run. Diagnose and fix failures from current logs; report separately which checks, browser flows, CI, and deploy have actually passed.

## Cost-aware routing

Do not create a router agent. Route work directly and avoid agents unless parallel work materially shortens a bounded task.

| Work | Spawn policy |
| --- | --- |
| Simple inspection, one file, command verification | Work locally or one `gpt-5.6-terra` agent at `low`. |
| Independent code/test or design/research tracks | Up to two `gpt-5.6-terra` agents at `medium`, each with explicit file ownership. |
| Cross-domain regression, migration, security, or repeated evidence-backed failure | One `gpt-5.6-terra` agent at `high`; use `xhigh` only when the evidence cannot be resolved at `high`. |

Never select Sol or ultra without the user's explicit override. Do not duplicate scouting, repeatedly poll unchanged state, or launch agents for work that takes less time to do locally. Subagents receive the same policy and must preserve unrelated work.
