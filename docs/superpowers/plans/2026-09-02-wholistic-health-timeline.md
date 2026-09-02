# Wholistic Health Timeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `/health` the single factual health-management timeline, with compact period spans, event-level cycle timing, archived resolved concerns, and independently consented period sharing.

**Architecture:** Keep all health and period rows owned by the selected profile owner. Add `period_role` to the existing access grant and resolve it through one narrow authorization helper. Return a typed mixed timeline of health occurrences and period spans; the frontend renders it as one chronology and reuses the existing quick-log and period editor.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic/SQLite, Pydantic, React 19, TypeScript, TanStack Query, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-09-02-wholistic-health-timeline-design.md`

## Global Constraints

- `period_role` is `none | viewer | contributor | manager`, defaults to `none`, and is independent of health `role`.
- Owner only manages invitations and grants. General health access is still required before any period access can work.
- Period data and cycle labels return only with period-view permission; denied shared access remains a 404.
- All health and period rows remain owner-scoped, while `recorded_by_user_id` records the actor on newly created period rows.
- The default timeline contains only open concern occurrences and compact period spans. Archive contains resolved concern occurrences; periods remain present.
- Period timing is factual or explicitly estimated. No phase, fertility, diagnosis, or causality claims.
- Reuse existing components and APIs; do not add a new route, dependency, or sharing table.
- Before every commit run `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run lint`.

---

## File structure

| File | Responsibility |
| --- | --- |
| `backend/alembic/versions/*period_access*.py` | Add/backfill independent period grant and immutable period authors. |
| `backend/app/domains/health/{models,schemas,access,access_router,periods,period_router}.py` | Persist/authorize period sharing and return safe response data. |
| `backend/app/domains/health/{occurrences,occurrence_router,briefs,brief_router,merge_router}.py` | Compose a permission-safe mixed timeline and prevent secondary period leaks. |
| `frontend/src/{types/health.ts,api/health.ts,contexts/HealthProfileContext.tsx}` | Expose typed period grants and independent UI capabilities. |
| `frontend/src/{hooks/usePeriod.ts,hooks/useHealthTimeline.ts}` | Profile-safe cache/query handling. |
| `frontend/src/{pages/WholeHealth.tsx,components/PeriodTab.tsx,components/HealthAccessPanel.tsx}` | Render and manage the approved health surface. |
| `frontend/src/{pages/Fitness.tsx,pages/MentalHealth.tsx,components/FitnessHeader.tsx,widgets/JarvisNotices.tsx}` | Remove legacy issue/period entry points. |

## Task 1: Persist and authorize independent period grants

**Files:**
- Modify: `backend/app/domains/health/models.py`, `schemas.py`, `access.py`, `access_router.py`
- Create: `backend/alembic/versions/2026_09_02_period_access_grants.py`
- Test: `backend/tests/domains/test_health_access.py`, `backend/tests/domains/test_health_migration.py`

**Interfaces:** Produces `period_role` on access request/response/profile contracts and `resolve_period_profile(db, actor_id, profile_user_id, required)` where `required` is `view`, `add`, or `manage`.

- [ ] **Step 1: Write failing migration and authorization tests**

```python
async def test_period_role_defaults_to_none_and_denies_shared_view(db, owner, member):
    grant = await grant_active_health_access(db, owner.id, member.id, "manager")
    assert grant.period_role == "none"
    with pytest.raises(LookupError):
        await resolve_period_profile(db, member.id, owner.id, "view")

async def test_period_role_matrix(db, owner, member):
    for role, allowed in {"viewer": {"view"}, "contributor": {"view", "add"}, "manager": {"view", "add", "manage"}}.items():
        await set_period_role(db, owner.id, member.id, role)
        for action in {"view", "add", "manage"}:
            if action in allowed:
                assert (await resolve_period_profile(db, member.id, owner.id, action)).id == owner.id
            else:
                with pytest.raises(LookupError): await resolve_period_profile(db, member.id, owner.id, action)
```

- [ ] **Step 2: Verify RED**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_migration.py -v`

Expected: FAIL because `period_role` and `resolve_period_profile` do not exist.

- [ ] **Step 3: Add the smallest data and access boundary**

```python
PERIOD_ROLE_ACTIONS = {"none": set(), "viewer": {"view"}, "contributor": {"view", "add"}, "manager": {"view", "add", "manage"}}

async def resolve_period_profile(db, actor_id, requested_owner_id, required):
    owner = await resolve_health_profile(db, actor_id, requested_owner_id, "view")
    if owner.id != actor_id:
        grant = await active_grant(db, owner.id, actor_id)
        if grant is None or required not in PERIOD_ROLE_ACTIONS[grant.period_role]:
            raise LookupError("Health profile not found")
    return owner
```

The migration adds `health_profile_access.period_role` with default `none`, then adds and backfills non-null `recorded_by_user_id` from `user_id` on `menstrual_cycles` and `menstrual_bleed_days`. Its guarded downgrade refuses non-none grants or collaborator-authored period rows.

- [ ] **Step 4: Verify GREEN and commit**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_migration.py -v && uv run ruff check . && uv run ruff format .`

Commit: `git add backend/app/domains/health backend/alembic/versions backend/tests/domains/test_health_access.py backend/tests/domains/test_health_migration.py && git commit -m "feat: add period sharing grants"`

## Task 2: Authorize period APIs and produce the mixed timeline

**Files:**
- Modify: `backend/app/domains/health/{period_router,periods,schemas,occurrences,occurrence_router,briefs,brief_router,merge_router}.py`
- Test: `backend/tests/domains/test_health_periods.py`, `test_health_occurrences.py`, `test_health_access.py`

**Interfaces:** Period routes take `profile_user_id`; `list_timeline(..., status, include_period_data)` returns occurrence items plus `item_type="period"` spans. Periods use `view/add/manage`; the timeline falls back to occurrences only when general health view exists but period view does not.

- [ ] **Step 1: Write failing role and timeline tests**

```python
async def test_period_contributor_writes_owner_period_and_manager_corrects(client, owner, contributor_headers, manager_headers):
    assert (await client.post("/api/health/period/cycles", params={"profile_user_id": owner.id}, headers=contributor_headers, json={"start_date": "2026-09-01"})).status_code == 200
    assert (await client.delete("/api/health/period/cycles/2026-09-01", params={"profile_user_id": owner.id}, headers=contributor_headers)).status_code == 404
    assert (await client.delete("/api/health/period/cycles/2026-09-01", params={"profile_user_id": owner.id}, headers=manager_headers)).status_code == 200

async def test_timeline_defaults_to_open_occurrences_and_period_span(client, auth_headers):
    items = (await client.get("/api/health/timeline", headers=auth_headers, params={"date_from": "2026-09-01", "date_to": "2026-09-30"})).json()
    assert {item["item_type"] for item in items} == {"occurrence", "period"}
    assert all(item.get("issue_status") != "resolved" for item in items if item["item_type"] == "occurrence")
```

- [ ] **Step 2: Verify RED**

Run: `cd backend && uv run pytest tests/domains/test_health_periods.py tests/domains/test_health_occurrences.py tests/domains/test_health_access.py -v`

Expected: FAIL because shared period requests are rejected and the timeline is occurrence-only.

- [ ] **Step 3: Implement only the contract above**

Replace `_reject_shared_profile` with `resolve_period_profile`, preserve the resolved owner’s female-profile guard, and pass the actor as immutable author on new rows. `list_timeline` filters occurrences by requested `open`/`resolved` status, calculates cycle labels only when `include_period_data`, aggregates each overlapping cycle into one span with flow summary, and sorts all items by start date. Compute the period capability separately in the timeline router so a health viewer with period `none` still receives concern occurrences without a label or span. Apply that same capability to issue overlap, merge candidates, and visit-brief cycle content.

- [ ] **Step 4: Verify GREEN and commit**

Run: `cd backend && uv run pytest tests/domains/test_health_periods.py tests/domains/test_health_occurrences.py tests/domains/test_health_access.py tests/domains/test_health_merges.py -v && uv run ruff check . && uv run ruff format .`

Commit: `git add backend/app/domains/health backend/tests/domains/test_health_periods.py backend/tests/domains/test_health_occurrences.py backend/tests/domains/test_health_access.py backend/tests/domains/test_health_merges.py && git commit -m "feat: share period records in health timeline"`

## Task 3: Thread independent period capabilities through the client

**Files:**
- Modify: `frontend/src/types/health.ts`, `api/health.ts`, `contexts/HealthProfileContext.tsx`, `hooks/usePeriod.ts`, `hooks/useHealthTimeline.ts`, `components/HealthAccessPanel.tsx`
- Test: `frontend/src/__tests__/{api/health.test.ts,contexts/HealthProfileContext.test.tsx,components/HealthAccessPanel.test.tsx}`

**Interfaces:** `HealthProfileContext` exposes `canViewPeriod`, `canAddPeriod`, `canManagePeriod`; period hook passes `profile_user_id` to every call and invalidates both period and health-timeline cache keys.

- [ ] **Step 1: Write failing client tests**

```tsx
it("does not derive period capability from general contributor access", () => {
  render(<HealthProfileProvider><Probe /></HealthProfileProvider>);
  expect(screen.getByText("period-view:false")).toBeVisible();
});

it("invites with period access defaulted to none", async () => {
  render(<HealthAccessPanel />);
  await userEvent.click(screen.getByRole("button", { name: "Send invitation" }));
  expect(inviteHealthAccess).toHaveBeenCalledWith(expect.objectContaining({ period_role: "none" }));
});
```

- [ ] **Step 2: Verify RED**

Run: `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm test -- --run src/__tests__/contexts/HealthProfileContext.test.tsx src/__tests__/components/HealthAccessPanel.test.tsx src/__tests__/api/health.test.ts`

Expected: FAIL because period roles/capabilities are absent.

- [ ] **Step 3: Add typed contracts and cache isolation**

Add `PeriodAccessRole`, access/profile period role fields, and discriminated timeline types. Keep `?profile=` ownership in the existing provider; derive period capabilities from its period role only. Add side-by-side Health and Period selects to invitations and members, defaulting period to none. Include the selected profile in every period query/mutation key and invalidate `['health', 'period']` plus `['health', 'timeline']` after a mutation.

- [ ] **Step 4: Verify GREEN and commit**

Run: `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm test -- --run src/__tests__/contexts/HealthProfileContext.test.tsx src/__tests__/components/HealthAccessPanel.test.tsx src/__tests__/api/health.test.ts && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run lint`

Commit: `git add frontend/src/types/health.ts frontend/src/api/health.ts frontend/src/contexts/HealthProfileContext.tsx frontend/src/hooks frontend/src/components/HealthAccessPanel.tsx frontend/src/__tests__ && git commit -m "feat: expose period sharing permissions"`

## Task 4: Deliver the sole health-management page and remove legacy tabs

**Files:**
- Modify: `frontend/src/pages/{WholeHealth,Fitness,MentalHealth}.tsx`, `components/{PeriodTab,FitnessHeader}.tsx`, `widgets/JarvisNotices.tsx`
- Test: `frontend/src/__tests__/pages/{WholeHealth,Fitness,MentalHealth}.test.tsx`, `frontend/src/__tests__/components/{PeriodTab,FitnessHeader}.test.tsx`

**Interfaces:** `/health` is the only concern/period UI; default display requests open occurrences plus periods; Archive requests resolved concerns plus periods. `PeriodTab` receives selected profile capability and preserves draft on a 404.

- [ ] **Step 1: Write failing page tests**

```tsx
it("shows open concerns and compact period spans by default", async () => {
  render(wrap("/health"));
  expect(await screen.findByText("Period")).toBeVisible();
  expect(screen.queryByText("Resolved headache")).not.toBeInTheDocument();
});

it("moves resolved concerns to archive without removing periods", async () => {
  render(wrap("/health"));
  await userEvent.click(screen.getByRole("link", { name: /archive/i }));
  expect(await screen.findByText("Resolved headache")).toBeVisible();
  expect(screen.getByText("Period")).toBeVisible();
});
```

- [ ] **Step 2: Verify RED**

Run: `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm test -- --run src/__tests__/pages/WholeHealth.test.tsx src/__tests__/pages/Fitness.test.tsx src/__tests__/pages/MentalHealth.test.tsx src/__tests__/components/PeriodTab.test.tsx`

Expected: FAIL because the page is a week-only occurrence list and legacy tabs still render.

- [ ] **Step 3: Implement the approved minimum**

Render the title, accessible people icon, record/log actions, a separate Show/Date range control row, mixed timeline cards, and Archive below the timeline. Reuse `HealthQuickLog` and `PeriodTab` rather than introducing a new concern or period editor. Show `Cycle at onset` only when returned. Make `PeriodTab` profile/role aware and preserve its draft after the existing shared-profile access-change error. Delete issue/period tabs from Physical and Mental and their dead notice suppression; do not add redirects or new routes.

- [ ] **Step 4: Verify GREEN and commit**

Run: `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm test -- --run src/__tests__/pages/WholeHealth.test.tsx src/__tests__/pages/Fitness.test.tsx src/__tests__/pages/MentalHealth.test.tsx src/__tests__/components/PeriodTab.test.tsx src/__tests__/components/FitnessHeader.test.tsx && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run lint && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run build`

Commit: `git add frontend/src/pages frontend/src/components/PeriodTab.tsx frontend/src/components/FitnessHeader.tsx frontend/src/widgets/JarvisNotices.tsx frontend/src/__tests__ && git commit -m "feat: consolidate health timeline"`

## Task 5: Integrate and verify the permission matrix

**Files:**
- Modify only any failed focused test or production file from Tasks 1–4.
- Test: affected backend/frontend tests plus authenticated browser checks.

- [ ] **Step 1: Run cross-layer regression commands**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_periods.py tests/domains/test_health_occurrences.py tests/domains/test_health_merges.py -v && uv run ruff check . && uv run ruff format .`

Run: `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm test -- --run src/__tests__/pages/WholeHealth.test.tsx src/__tests__/components/HealthAccessPanel.test.tsx src/__tests__/components/PeriodTab.test.tsx && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run lint && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run build`

- [ ] **Step 2: Run authenticated browser checks**

Use the repo-local `local-browser-testing` workflow with the test credentials from `.env.test.local`. Verify owner and viewer/contributor/manager profiles; period `none/view/contributor/manager`; period grant revoke while editor is open; default/open/archive, empty/populated, desktop, and mobile health views.

- [ ] **Step 3: Commit only necessary integration fixes**

Run the exact focused command that failed, then the commands in Step 1. Commit: `git add <scoped files> && git commit -m "fix: verify wholistic health permissions"`.

## Plan self-review

- Spec coverage: Tasks 1–2 implement separate consent, non-leaking authorization, author records, compact spans, cycle labels, archive data, and secondary read gates. Tasks 3–4 implement controls, visual hierarchy, profile-safe editors, and removal of duplicate pages. Task 5 verifies all specified roles and UI states.
- Type consistency: backend uses `period_role` and actions `view/add/manage`; frontend uses `PeriodAccessRole` and `canViewPeriod/canAddPeriod/canManagePeriod`; the mixed payload uses `item_type`.
- Scope: no new table, route, dependency, fertility feature, or unrelated data-sharing surface is introduced.
