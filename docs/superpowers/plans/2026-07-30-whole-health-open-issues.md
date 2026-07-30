# Whole Health and Open Issues Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users resolve and reopen health issues without losing history, prepare one deliberate combined visit brief from open physical and mental concerns, and review records in a factual Whole Health timeline.

**Architecture:** Keep `HealthIssue.domain` as `physical` or `mental`; add lifecycle state to that existing model. Extend only visit-brief scope with `combined`, validating selected issues by ownership rather than inventing a shared issue type. Whole Health is a read-only occurrence-plus-issue projection, not a correlations table or AI analytics subsystem.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, Pydantic, React, TypeScript, TanStack Query, Vitest, Testing Library.

## Global Constraints

- Existing Physical and Mental quick logs and default histories remain separate.
- Resolving is a user-organisational state, never a diagnosis or deletion; all related occurrences, aliases, attachments, merge history, and briefs remain reachable.
- Do not merge physical and mental issues or auto-resolve/auto-select sensitive issues.
- Brief and timeline copy may describe recorded date overlap only; never causality, diagnosis, or treatment advice.
- Reuse the existing `HealthIssue`, `HealthOccurrence`, `VisitBrief`, `assemble_content`, and health React Query patterns; add no dependency or new persistence table.
- Before every implementation commit run `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `backend/alembic/versions/2026_07_30_whole_health_open_issues.py` | Add issue lifecycle columns and permit `combined` only on visit briefs. |
| `backend/app/domains/health/models.py` | Map issue lifecycle fields and expanded brief check constraint. |
| `backend/app/domains/health/constants.py` | Keep issue domains separate from `BRIEF_SCOPES`. |
| `backend/app/domains/health/schemas.py` | Expose lifecycle, combined brief scope, timeline display, and resolution payloads. |
| `backend/app/domains/health/occurrences.py` | Shared owned-issue lifecycle and timeline-query helpers. |
| `backend/app/domains/health/occurrence_router.py` | Resolve/reopen, status-filtered history, and timeline routes. |
| `backend/app/domains/health/briefs.py` | Validate combined selections and render domain sections. |
| `backend/app/domains/health/brief_router.py` | Validate/list brief scopes separately from issue domains. |
| `frontend/src/types/health.ts`, `frontend/src/api/health.ts` | Match the new HTTP contract. |
| `frontend/src/hooks/useHealthIssues.ts`, `frontend/src/hooks/useHealthTimeline.ts` | Cached issue-status and Whole Health reads. |
| `frontend/src/components/HealthIssueCard.tsx`, `HealthIssuesTab.tsx` | Resolve/reopen control and reachable resolved history. |
| `frontend/src/components/VisitBriefBuilder.tsx`, `frontend/src/pages/HealthVisitBrief.tsx` | Combined scope and grouped, intentionally selected issues. |
| `frontend/src/pages/WholeHealth.tsx`, `frontend/src/App.tsx`, `frontend/src/components/TopNav.tsx`, `AppShell.tsx`, `CompanionRail.tsx` | Route and navigation for the read-only timeline. |
| `backend/tests/domains/test_health_occurrences.py`, `test_health_briefs.py` | Ownership, lifecycle, timeline, and brief regressions. |
| `frontend/src/__tests__/components/HealthIssueCard.test.tsx`, `HealthIssuesTab.test.tsx`, `pages/HealthVisitBrief.test.tsx`, `pages/WholeHealth.test.tsx` | UI and payload regressions. |

## Task 1: Persist lifecycle state and distinguish brief scopes

**Files:**
- Create: `backend/alembic/versions/2026_07_30_whole_health_open_issues.py`
- Modify: `backend/app/domains/health/models.py`, `backend/app/domains/health/constants.py`, `backend/app/domains/health/schemas.py`
- Test: `backend/tests/domains/test_health_occurrences.py`

**Interfaces:**
- Produces `HealthIssue.status: Literal["open", "resolved"]`, `HealthIssue.resolved_at: date | None`, and `BRIEF_SCOPES = ("physical", "mental", "combined")`.
- Produces `HealthIssueStatusUpdate(status: Literal["resolved", "open"])`, `HealthTimelineItem`, and `VisitBriefScope` in API schemas.

- [ ] **Step 1: Write the failing model/schema tests.**

```python
issue = HealthIssue(...)
assert issue.status == "open"
assert issue.resolved_at is None
assert VisitBriefCreate(
    domain="combined", date_from=date(2026, 7, 1), date_to=date(2026, 7, 31), issue_ids=["issue"]
).domain == "combined"
```

- [ ] **Step 2: Run the focused test and confirm the missing fields/scope fail.**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -q`

- [ ] **Step 3: Add the minimum migration and mappings.**

Add non-null `status` with server default `open` and nullable `resolved_at` to `health_issues`; add a `status IN ('open','resolved')` check. Recreate/alter the SQLite `visit_briefs` domain check to permit `combined`, preserving all existing rows and the existing date-range check/index. In models and schemas, keep `HEALTH_DOMAINS` unchanged and validate brief scope using a new `BRIEF_SCOPES` constant.

- [ ] **Step 4: Run migration and focused tests.**

Run: `cd backend && uv run alembic upgrade head && uv run pytest tests/domains/test_health_occurrences.py -q`

- [ ] **Step 5: Commit the persistence contract.**

```bash
git add backend/alembic/versions/2026_07_30_whole_health_open_issues.py backend/app/domains/health/{models,constants,schemas}.py backend/tests/domains/test_health_occurrences.py
git commit -m "feat: add health issue lifecycle state"
```

## Task 2: Add owned resolve/reopen, status-filtered histories, and timeline read API

**Files:**
- Modify: `backend/app/domains/health/occurrences.py`, `backend/app/domains/health/occurrence_router.py`
- Test: `backend/tests/domains/test_health_occurrences.py`

**Interfaces:**
- Consumes `HealthIssue.status`, `HealthIssue.resolved_at`, and `HealthIssueStatusUpdate` from Task 1.
- Produces `POST /api/health/issues/{issue_id}/resolve`, `POST /api/health/issues/{issue_id}/reopen`, `GET /api/health/issues?domain=&status=open|resolved|all`, and `GET /api/health/timeline?date_from=&date_to=`.

- [ ] **Step 1: Write failing route tests.**

```python
resolved = await client.post(f"/api/health/issues/{issue_id}/resolve", headers=auth_headers)
assert resolved.json()["status"] == "resolved"
assert resolved.json()["resolved_at"] == "2026-07-30"
assert await client.get("/api/health/issues", params={"domain": "physical"}).json() == []
assert (await client.get("/api/health/issues", params={"domain": "physical", "status": "resolved"})).json()[0]["id"] == issue_id
assert {row["domain"] for row in (await client.get("/api/health/timeline", params={"date_from": "2026-07-01", "date_to": "2026-07-31"})).json()} == {"physical", "mental"}
```

Include foreign-user 404, merged-source 409, reopen clearing `resolved_at`, and an overlapping occurrence range in the timeline test.

- [ ] **Step 2: Run the tests to verify endpoint absence.**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -q`

- [ ] **Step 3: Implement minimal shared helpers and routes.**

In `occurrences.py`, add `set_issue_status(db, user_id, issue_id, status, resolved_at)` that verifies ownership, rejects `merged_into_id`, sets `resolved_at` only for `resolved`, flushes, and returns the issue. Add `list_timeline(...)` joining occurrences to issues, filtering by user and existing date-overlap semantics, and returning a `HealthTimelineItem` projection ordered by start date/time/ID. In the router, use `today(db, current_user.id)` for resolve, filter issue lists by status with default `open`, and validate ranges before the timeline query.

- [ ] **Step 4: Run the focused backend suite.**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -q`

- [ ] **Step 5: Commit the lifecycle/read API.**

```bash
git add backend/app/domains/health/{occurrences,occurrence_router}.py backend/tests/domains/test_health_occurrences.py
git commit -m "feat: expose open health issues and whole health timeline"
```

## Task 3: Support combined visit briefs without weakening record validation

**Files:**
- Modify: `backend/app/domains/health/briefs.py`, `backend/app/domains/health/brief_router.py`
- Test: `backend/tests/domains/test_health_briefs.py`

**Interfaces:**
- Consumes `BRIEF_SCOPES` and `VisitBrief.domain == "combined"` from Task 1.
- Produces combined briefs that accept owned issue IDs from both domains and render separate `Physical health` / `Mental health` sections.

- [ ] **Step 1: Write failing combined-brief tests.**

```python
brief = await create_brief(db, user.id, VisitBriefCreate(
    domain="combined", date_from=date(2026, 7, 1), date_to=date(2026, 7, 31),
    issue_ids=[physical.id, mental.id],
))
assert "Physical health" in brief.content_text
assert "Mental health" in brief.content_text
with pytest.raises(LookupError):
    await create_brief(db, user.id, VisitBriefCreate(
        domain="combined", date_from=date(2026, 7, 1), date_to=date(2026, 7, 31), issue_ids=[foreign.id]
    ))
```

Also assert existing one-domain briefs still reject an issue from the other domain, selected excerpts/images remain limited to selected issue occurrences, and same-date copy says “recorded on” rather than “caused”.

- [ ] **Step 2: Run the brief test file and confirm the combined scope fails.**

Run: `cd backend && uv run pytest tests/domains/test_health_briefs.py -q`

- [ ] **Step 3: Change selection validation and rendering.**

Make `_issues` accept a brief scope: for `combined`, filter only by user and selected IDs; for physical/mental retain the exact domain filter. Keep issue order from `issue_ids`. In `assemble_content`, add headings only for a combined brief, preserving every current per-issue summary and disclaimer. Add a factual, optional same-date summary only from selected occurrences; do not use an LLM or infer a relationship. Make list-route scope validation use `BRIEF_SCOPES` rather than `HEALTH_DOMAINS`.

- [ ] **Step 4: Run the focused brief suite.**

Run: `cd backend && uv run pytest tests/domains/test_health_briefs.py -q`

- [ ] **Step 5: Commit the combined brief backend.**

```bash
git add backend/app/domains/health/{briefs,brief_router}.py backend/tests/domains/test_health_briefs.py
git commit -m "feat: support combined health visit briefs"
```

## Task 4: Update health history and visit-brief UI contracts

**Files:**
- Modify: `frontend/src/types/health.ts`, `frontend/src/api/health.ts`, `frontend/src/hooks/useHealthIssues.ts`, `frontend/src/components/HealthIssueCard.tsx`, `frontend/src/components/HealthIssuesTab.tsx`, `frontend/src/components/VisitBriefBuilder.tsx`, `frontend/src/pages/HealthVisitBrief.tsx`
- Test: `frontend/src/__tests__/components/HealthIssueCard.test.tsx`, `frontend/src/__tests__/components/HealthIssuesTab.test.tsx`, `frontend/src/__tests__/pages/HealthVisitBrief.test.tsx`

**Interfaces:**
- Consumes Task 2 lifecycle routes and status-filtered lists plus Task 3 combined `VisitBriefScope`.
- Produces a resolved-history control, `resolveHealthIssue`/`reopenHealthIssue`, and a combined builder that submits `{ domain: "combined", issue_ids }` only after deliberate selection.

- [ ] **Step 1: Write failing UI tests.**

```tsx
fireEvent.click(screen.getByRole("button", { name: "Mark as resolved" }));
expect(resolveHealthIssue).toHaveBeenCalledWith("headache");
expect(screen.getByRole("link", { name: "Resolved concerns" })).toBeVisible();
render(<MemoryRouter initialEntries={["/health/visit-brief?domain=combined"]}><HealthVisitBrief /></MemoryRouter>);
expect(screen.getByRole("heading", { name: "Open physical concerns" })).toBeVisible();
expect(screen.getByRole("heading", { name: "Open mental concerns" })).toBeVisible();
```

Assert an empty issue selection disables creation, a resolved issue is reachable after switching the history state, and selected cross-domain IDs are the only IDs submitted.

- [ ] **Step 2: Run the targeted frontend tests to verify failure.**

Run: `cd frontend && npx vitest run src/__tests__/components/HealthIssueCard.test.tsx src/__tests__/components/HealthIssuesTab.test.tsx src/__tests__/pages/HealthVisitBrief.test.tsx`

- [ ] **Step 3: Implement the contract and smallest UI changes.**

Add `HealthIssueStatus`, `VisitBriefScope`, lifecycle fields, and timeline types. Extend API and `useHealthIssues` filters while retaining query keys that start `['health']`. Add resolve/reopen to the existing expanded issue card and an Open/Resolved history toggle in `HealthIssuesTab`; keep resolved cards fully expandable/editable. Make `HealthVisitBrief` accept `domain=combined`, query both domains, and pass grouped issues into `VisitBriefBuilder`. Keep one-domain routes unchanged. In the builder, render domain groups for combined scope and retain the existing details/excerpts/image behavior.

- [ ] **Step 4: Run targeted frontend tests.**

Run: `cd frontend && npx vitest run src/__tests__/components/HealthIssueCard.test.tsx src/__tests__/components/HealthIssuesTab.test.tsx src/__tests__/pages/HealthVisitBrief.test.tsx`

- [ ] **Step 5: Commit the health UI flow.**

```bash
git add frontend/src/{types/health.ts,api/health.ts,hooks/useHealthIssues.ts,components/HealthIssueCard.tsx,components/HealthIssuesTab.tsx,components/VisitBriefBuilder.tsx,pages/HealthVisitBrief.tsx,__tests__/components/HealthIssueCard.test.tsx,__tests__/components/HealthIssuesTab.test.tsx,__tests__/pages/HealthVisitBrief.test.tsx}
git commit -m "feat: manage resolved health issues in the UI"
```

## Task 5: Build the read-only Whole Health surface

**Files:**
- Create: `frontend/src/hooks/useHealthTimeline.ts`, `frontend/src/pages/WholeHealth.tsx`, `frontend/src/__tests__/pages/WholeHealth.test.tsx`
- Modify: `frontend/src/api/health.ts`, `frontend/src/App.tsx`, `frontend/src/components/TopNav.tsx`, `frontend/src/components/AppShell.tsx`, `frontend/src/components/CompanionRail.tsx`

**Interfaces:**
- Consumes `GET /api/health/timeline` from Task 2 and its `HealthTimelineItem[]` response.
- Produces `/health`, a date-range-controlled cross-domain timeline, and routes into `/health/visit-brief?domain=combined`.

- [ ] **Step 1: Write failing page tests.**

```tsx
render(<WholeHealth />);
expect(await screen.findByText("Your recorded week")).toBeVisible();
expect(screen.getByText("Headache")).toBeVisible();
expect(screen.getByText("Anxiety")).toBeVisible();
expect(screen.getByRole("link", { name: "Prepare a visit brief" })).toHaveAttribute("href", "/health/visit-brief?domain=combined");
```

Assert a same-day note reads “recorded on the same day” and never contains causal copy; assert the empty state invites the user to log from the domain-specific pages.

- [ ] **Step 2: Run the new page test to confirm it fails.**

Run: `cd frontend && npx vitest run src/__tests__/pages/WholeHealth.test.tsx`

- [ ] **Step 3: Implement a small read-only page.**

Add `getHealthTimeline` and a single-query `useHealthTimeline`. `WholeHealth` owns the date range, renders the established warm card-first timeline, preserves visible physical/mental labels, and computes only a deterministic same-day overlap sentence from returned rows. Add the route and a `Whole Health` item to Track navigation and page maps so the shell/rail treats it as a health surface. Do not add write controls, charts, or an assistant recommendation panel.

- [ ] **Step 4: Run page and navigation tests.**

Run: `cd frontend && npx vitest run src/__tests__/pages/WholeHealth.test.tsx src/__tests__/pages/HealthVisitBrief.test.tsx`

- [ ] **Step 5: Commit Whole Health.**

```bash
git add frontend/src/{api/health.ts,hooks/useHealthTimeline.ts,pages/WholeHealth.tsx,App.tsx,components/TopNav.tsx,components/AppShell.tsx,components/CompanionRail.tsx,__tests__/pages/WholeHealth.test.tsx}
git commit -m "feat: add whole health timeline"
```

## Task 6: Verify the feature as a complete health flow

**Files:**
- Modify only if verification exposes a scoped defect.
- Test: backend health tests and frontend health/page tests above.

**Interfaces:**
- Consumes all prior tasks.
- Produces evidence that the migration, API, UI, and authenticated browser flows work together.

- [ ] **Step 1: Run backend health coverage and migration.**

Run:

```bash
cd backend
uv run alembic upgrade head
uv run pytest tests/domains/test_health_occurrences.py tests/domains/test_health_briefs.py -q
```

- [ ] **Step 2: Run frontend focused checks and production checks.**

Run:

```bash
cd frontend
npx vitest run src/__tests__/components/HealthIssueCard.test.tsx src/__tests__/components/HealthIssuesTab.test.tsx src/__tests__/pages/HealthVisitBrief.test.tsx src/__tests__/pages/WholeHealth.test.tsx
npm run typecheck
npm run build
```

- [ ] **Step 3: Run required lint/format gates.**

Run:

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
```

- [ ] **Step 4: Browser-check authenticated flows.**

Use `local-browser-testing` from `/login`; verify `/fitness?tab=issues` and `/mental-health?tab=issues` can resolve and reopen an issue while leaving its detail reachable; verify `/health` on desktop/mobile; verify `/health/visit-brief?domain=combined` groups Open issues and requires selection. Check console/network errors, then remove only temporary test records created during the walkthrough.

- [ ] **Step 5: Commit any scoped verification fix and publish only with explicit approval.**

Run this commit only when verification required a source change: stage exactly the files changed by that demonstrated failure and commit them as `fix: complete whole health flow`. Otherwise make no verification commit. Do not push or publish without the user's approval.

## Plan self-review

- **Spec coverage:** Task 1 provides persistent lifecycle and combined scope; Task 2 provides open/resolved visibility, ownership, and the read model; Task 3 preserves brief safety while enabling combined selection; Task 4 implements resolved history and the builder; Task 5 implements the approved Whole Health surface; Task 6 verifies the full feature.
- **No-placeholder check:** Every task names concrete files, interfaces, commands, regression assertions, and commit scope. The only intentionally conditional item is a verification fix, which is not presumed to exist.
- **Type consistency:** `HealthIssue.status`, `resolved_at`, `BRIEF_SCOPES`, `VisitBrief.domain`, `HealthTimelineItem`, and the route signatures are introduced before their consuming tasks.
