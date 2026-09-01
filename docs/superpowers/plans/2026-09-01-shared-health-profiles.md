# Shared Health Profiles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an account owner share their health profile with existing Jarvis users through owner-controlled roles, immediate attributed contributions, and owner-scoped AI/brief data.

**Architecture:** Existing health rows remain owned by the profile owner’s `user_id`; no data is copied. A small health-access table authorizes an actor against an explicit `profile_user_id`, while `HealthOccurrence.recorded_by_user_id` preserves immutable record attribution. The UI carries the selected profile in its URL query and passes it only to health endpoints.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic/SQLite, Pydantic, React 19, TypeScript, TanStack Query, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-09-01-shared-health-profiles-design.md`

## Global Constraints

- Health sharing is account-to-account; only an existing Jarvis account may be invited.
- Keep health ownership on the profile owner’s existing `user_id`; never copy records between accounts.
- Roles are `viewer`, `contributor`, `manager`, and implicit `owner`; only the owner administers access.
- Contributor writes are immediate, immutable-attribution health observations and enter only the owner’s health AI/brief inputs.
- Shared access excludes periods, attachments, journal-derived suggestions, Telegram, Journal, Planner, bell, profile demographics, and all non-health AI context.
- Return `404` for profile-scoped resources the actor cannot access; never trust a client-supplied author ID.
- Preserve factual, patient-reported wording; do not add diagnosis, causality, treatment advice, or clinical claims.
- Before each commit run `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`.

---

## File structure

| File | Responsibility |
| --- | --- |
| `backend/app/domains/health/access.py` | Access-role constants, invitation lifecycle, and one effective-owner authorization boundary. |
| `backend/app/domains/health/access_router.py` | Owner access management and recipient invitation endpoints. |
| `backend/app/domains/health/models.py` | `HealthProfileAccess` and immutable occurrence author field. |
| `backend/app/domains/health/schemas.py` | Access, profile, and author response contracts. |
| `backend/app/domains/health/occurrences.py` | Write attribution and owner-scoped occurrence operations. |
| `backend/app/domains/health/*_router.py` | Resolve effective profile and enforce role per existing health action. |
| `backend/alembic/versions/2026_09_01_shared_health_profiles.py` | Schema/backfill migration. |
| `frontend/src/api/health.ts` | Typed health/profile-access client calls with optional profile query parameter. |
| `frontend/src/contexts/HealthProfileContext.tsx` | URL-backed selected profile and accessible-profile query. |
| `frontend/src/components/HealthProfileSelector.tsx` | Clear owner-named profile selector. |
| `frontend/src/components/HealthAccessPanel.tsx` | Owner invitation, role, revoke, and pending state UI. |
| `frontend/src/pages/HealthAccess.tsx` | Recipient invitation acceptance and owner management route. |
| Existing health hooks/components/pages | Thread selected profile, attribution, and permission gates through current surfaces. |

## Task 1: Persist sharing and isolate authorization

**Files:**
- Modify: `backend/app/domains/health/models.py`
- Modify: `backend/app/domains/health/schemas.py`
- Create: `backend/app/domains/health/access.py`
- Create: `backend/alembic/versions/2026_09_01_shared_health_profiles.py`
- Create: `backend/tests/domains/test_health_access.py`

**Interfaces:**
- Produces `HealthProfileAccess`, `HealthAccessRole`, `HealthProfileSummary`, `HealthAccessResponse`, and `resolve_health_profile(db, actor_id, requested_owner_id, required_role)`.
- `resolve_health_profile` returns the owner’s `User` for owner/self access or an active access grant; it raises `LookupError` for all denied/pending/revoked states.

- [ ] **Step 1: Write the failing model/service tests**

```python
async def test_contributor_resolves_only_after_acceptance(db, owner, member):
    await invite_health_member(db, owner.id, member.email, "contributor")
    with pytest.raises(LookupError):
        await resolve_health_profile(db, member.id, owner.id, "view")
    await accept_health_invitation(db, member.id, owner.id)
    assert (await resolve_health_profile(db, member.id, owner.id, "add")).id == owner.id

async def test_viewer_cannot_add_and_revocation_hides_profile(db, owner, member):
    await grant_active_health_access(db, owner.id, member.id, "viewer")
    with pytest.raises(LookupError):
        await resolve_health_profile(db, member.id, owner.id, "add")
    await revoke_health_member(db, owner.id, member.id)
    with pytest.raises(LookupError):
        await resolve_health_profile(db, member.id, owner.id, "view")
```

- [ ] **Step 2: Run the focused test to verify it fails**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py -v`

Expected: FAIL because the health-access model and service do not exist.

- [ ] **Step 3: Add the minimal owner/membership model and migration**

```python
class HealthProfileAccess(Base):
    __tablename__ = "health_profile_access"
    __table_args__ = (UniqueConstraint("owner_user_id", "member_user_id"),)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    member_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")

class HealthOccurrence(Base):
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
```

The Alembic upgrade creates `health_profile_access`, constrains roles/status, adds and backfills `recorded_by_user_id = user_id`, then makes it non-null. Its downgrade must refuse while any active/pending grant exists or any occurrence has `recorded_by_user_id != user_id`, then remove only the new field/table.

- [ ] **Step 4: Implement access service and response schemas**

```python
ROLE_ACTIONS = {"viewer": {"view"}, "contributor": {"view", "add"}, "manager": {"view", "add", "manage_records", "manage_briefs"}}

async def resolve_health_profile(db, actor_id: str, requested_owner_id: str | None, required: str) -> User:
    owner_id = requested_owner_id or actor_id
    if owner_id == actor_id:
        return await required_user(db, owner_id)
    grant = await active_grant(db, owner_id, actor_id)
    if grant is None or required not in ROLE_ACTIONS[grant.role]:
        raise LookupError("Health profile not found")
    return await required_user(db, owner_id)
```

`HealthOccurrenceResponse` gains `recorded_by: HealthRecordAuthor` with `id` and `name`; it never returns email or profile details. `HealthTimelineItem` gains the same author field.

- [ ] **Step 5: Run focused backend checks**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_occurrences.py -v && uv run ruff check . && uv run ruff format .`

Expected: PASS, including migration backfill and role-denial assertions.

- [ ] **Step 6: Commit the schema boundary**

```bash
git add backend/app/domains/health backend/alembic/versions/2026_09_01_shared_health_profiles.py backend/tests/domains/test_health_access.py
git commit -m "feat: add shared health access model"
```

## Task 2: Expose invitation management and apply roles to health routes

**Files:**
- Create: `backend/app/domains/health/access_router.py`
- Modify: `backend/app/domains/health/router.py`
- Modify: `backend/app/domains/health/occurrence_router.py`
- Modify: `backend/app/domains/health/merge_router.py`
- Modify: `backend/app/domains/health/brief_router.py`
- Modify: `backend/app/domains/health/occurrences.py`
- Modify: `backend/tests/domains/test_health_access.py`
- Modify: `backend/tests/domains/test_health_occurrences.py`

**Interfaces:**
- Consumes `resolve_health_profile`, `invite_health_member`, `accept_health_invitation`, `update_health_member_role`, `revoke_health_member`, and `list_accessible_health_profiles` from Task 1.
- Produces `GET/POST/PATCH/DELETE /api/health/access`, recipient acceptance endpoints, and optional `profile_user_id` on the existing shared-health APIs.

- [ ] **Step 1: Write router tests for lifecycle and permissions**

```python
async def test_owner_invites_existing_user_and_member_accepts(client, owner_headers, member_headers):
    invite = await client.post("/api/health/access", headers=owner_headers,
        json={"email": "member@example.com", "role": "contributor"})
    assert invite.status_code == 201
    assert (await client.post(f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=member_headers)).status_code == 200

async def test_contributor_creates_attributed_owner_occurrence(client, owner, member_headers):
    response = await client.post("/api/health/occurrences", headers=member_headers,
        params={"profile_user_id": owner.id}, json={"domain": "physical", "issue_name": "Headache", "start_date": "2026-09-01"})
    assert response.status_code == 201
    assert response.json()["occurrence"]["recorded_by"]["name"] == "Member"

async def test_viewer_cannot_write_or_read_after_revocation(client, owner, viewer_headers):
    assert (await client.post("/api/health/occurrences", headers=viewer_headers, params={"profile_user_id": owner.id}, json=PAYLOAD)).status_code == 404
```

- [ ] **Step 2: Run route tests to verify they fail**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py -v`

Expected: FAIL because access endpoints and profile-aware route arguments do not exist.

- [ ] **Step 3: Add access routes without account enumeration**

```text
GET    /api/health/access                         owner: active/pending members
POST   /api/health/access                         owner: email + role; generic accepted response for unknown email
PATCH  /api/health/access/{access_id}             owner: change role
DELETE /api/health/access/{access_id}             owner: cancel or revoke
GET    /api/health/access/invitations             recipient: pending invitations
POST   /api/health/access/invitations/{id}/accept recipient: accept own invitation
GET    /api/health/profiles                       actor: self plus active shared profiles
```

`access_router` must be included before the generic `/issues/{issue_id}` router so static access paths remain unambiguous.

- [ ] **Step 4: Thread effective owner and actor through the permitted health operations**

```python
owner = await resolve_health_profile(db, current_user.id, profile_user_id, "add")
result = await resolve_quick_add(
    db, owner.id, payload, recorded_by_user_id=current_user.id,
)
```

Use `view` for issue/timeline/list/match reads, `add` for quick-log creation/extraction, `manage_records` for issue status, occurrence editing/deletion, and merge actions, and `manage_briefs` for all brief actions. Leave `period_router`, `suggestion_router`, attachment writes, and journal integrations self-owner-only by rejecting non-null `profile_user_id` before their normal work. Extend issue/list/detail queries to use the resolved owner ID and use `recorded_by_user_id` only at creation.

- [ ] **Step 5: Run focused regression checks**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_occurrences.py tests/domains/test_health_merges.py -v && uv run ruff check . && uv run ruff format .`

Expected: PASS; owner-only existing requests have no `profile_user_id` and remain unchanged.

- [ ] **Step 6: Commit API and authorization enforcement**

```bash
git add backend/app/domains/health backend/tests/domains/test_health_access.py backend/tests/domains/test_health_occurrences.py backend/tests/domains/test_health_merges.py
git commit -m "feat: authorize shared health profiles"
```

## Task 3: Add typed shared-profile client state and owner management UI

**Files:**
- Modify: `frontend/src/types/health.ts`
- Modify: `frontend/src/api/health.ts`
- Create: `frontend/src/contexts/HealthProfileContext.tsx`
- Create: `frontend/src/components/HealthProfileSelector.tsx`
- Create: `frontend/src/components/HealthAccessPanel.tsx`
- Create: `frontend/src/pages/HealthAccess.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/pages/WholeHealth.tsx`
- Create: `frontend/src/__tests__/components/HealthAccessPanel.test.tsx`
- Create: `frontend/src/__tests__/contexts/HealthProfileContext.test.tsx`

**Interfaces:**
- Consumes `/api/health/profiles` and Task 2 access endpoints.
- Produces `HealthProfileProvider`, `useHealthProfile()`, and health API methods that accept `profileUserId?: string`.

- [ ] **Step 1: Write failing UI tests**

```tsx
it("keeps the selected shared owner in the URL", async () => {
  renderProfileProvider("/health?profile=owner-2");
  expect(screen.getByText("Maya’s health")).toBeVisible();
});

it("lets an owner invite a contributor and revoke them", async () => {
  render(<HealthAccessPanel />);
  await userEvent.type(screen.getByLabelText("Email"), "aram@example.com");
  await userEvent.selectOptions(screen.getByLabelText("Access"), "contributor");
  await userEvent.click(screen.getByRole("button", { name: "Invite" }));
  expect(await screen.findByText("Invitation sent")).toBeVisible();
});
```

- [ ] **Step 2: Run the focused tests to verify they fail**

Run: `cd frontend && npm test -- --run src/__tests__/contexts/HealthProfileContext.test.tsx src/__tests__/components/HealthAccessPanel.test.tsx`

Expected: FAIL because shared-profile types, hooks, and panels do not exist.

- [ ] **Step 3: Implement URL-backed profile selection and typed APIs**

```ts
export type HealthProfile = { user_id: string; name: string; role: "owner" | HealthAccessRole };

export function profileParams(profileUserId?: string) {
  return profileUserId ? { profile_user_id: profileUserId } : undefined;
}
```

`HealthProfileProvider` reads `profile` from `useSearchParams`, fetches accessible profiles, selects self when absent/invalid, and exposes `profileUserId`, `profile`, `role`, `canAdd`, `canManageRecords`, `canManageBriefs`, and `setProfileUserId`. `setProfileUserId` updates only the health route’s query string; it never writes local storage or changes any other surface.

- [ ] **Step 4: Build the access page and owner panel**

Use existing warm cards, native `<select>`, and no new dependencies. `HealthAccessPanel` lists active and pending grants, labels each role in plain language, has email/role invitation controls, and exposes role changes/revocation only to the owner. `HealthAccess` also lists the signed-in recipient’s pending invitations and gives each an explicit **Accept** button. Add `/health/access` to `App.tsx` and link **Manage access** from `WholeHealth` only for the self profile.

- [ ] **Step 5: Run frontend tests and lint**

Run: `cd frontend && npm test -- --run src/__tests__/contexts/HealthProfileContext.test.tsx src/__tests__/components/HealthAccessPanel.test.tsx && npm run lint`

Expected: PASS; a selection remains visible after navigation and owner-only controls do not render for collaborators.

- [ ] **Step 6: Commit profile selection and access UI**

```bash
git add frontend/src/types/health.ts frontend/src/api/health.ts frontend/src/contexts/HealthProfileContext.tsx frontend/src/components/HealthProfileSelector.tsx frontend/src/components/HealthAccessPanel.tsx frontend/src/pages/HealthAccess.tsx frontend/src/App.tsx frontend/src/pages/WholeHealth.tsx frontend/src/__tests__
git commit -m "feat: add shared health profile controls"
```

## Task 4: Integrate shared-profile health surfaces and author attribution

**Files:**
- Modify: `frontend/src/pages/WholeHealth.tsx`
- Modify: `frontend/src/pages/Fitness.tsx`
- Modify: `frontend/src/pages/MentalHealth.tsx`
- Modify: `frontend/src/pages/HealthVisitBrief.tsx`
- Modify: `frontend/src/components/HealthIssuesTab.tsx`
- Modify: `frontend/src/components/HealthQuickLog.tsx`
- Modify: `frontend/src/components/HealthIssueCard.tsx`
- Modify: `frontend/src/components/HealthOccurrenceEditor.tsx`
- Modify: `frontend/src/hooks/useHealthIssues.ts`
- Modify: `frontend/src/hooks/useHealthTimeline.ts`
- Modify: `frontend/src/__tests__/components/HealthIssuesTab.test.tsx`
- Modify: `frontend/src/__tests__/pages/WholeHealth.test.tsx`
- Create: `frontend/src/__tests__/components/HealthProfileSelector.test.tsx`

**Interfaces:**
- Consumes `useHealthProfile()` from Task 3 and the actor/owner data returned by Task 2.
- Produces owner-named surface context, contributor quick logs, timeline/detail author lines, and role-gated actions.

- [ ] **Step 1: Write failing integration tests**

```tsx
it("shows the selected owner and record author on a shared timeline", () => {
  renderSharedWholeHealth({ name: "Maya", role: "contributor" });
  expect(screen.getByText("Maya’s recorded week")).toBeVisible();
  expect(screen.getByText("Added by Aram")).toBeVisible();
});

it("hides record-management actions from a contributor", () => {
  renderSharedIssues({ role: "contributor" });
  expect(screen.queryByRole("button", { name: /mark as resolved/i })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /save issue/i })).toBeVisible();
});
```

- [ ] **Step 2: Run the focused test to verify it fails**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthIssuesTab.test.tsx src/__tests__/pages/WholeHealth.test.tsx src/__tests__/components/HealthProfileSelector.test.tsx`

Expected: FAIL because current surfaces assume the authenticated user is the record owner and do not render authors or role gates.

- [ ] **Step 3: Pass the selected profile to health-only reads/writes**

Wrap health routes in `HealthProfileProvider`. Update health API functions/hooks to pass the provider’s `profileUserId`; include it in React Query keys to prevent cross-owner cache reuse. Add `HealthProfileSelector` above health content, and make all page headings/form labels explicit (for example, `Add an observation for Maya`).

- [ ] **Step 4: Gate actions and render factual attribution**

Show quick log only for `canAdd`; show resolve/reopen, merge, occurrence editor, and attachment controls only for `canManageRecords`; show visit-brief creation/editing only for `canManageBriefs`. Add `Added by {name}` below each timeline item and expanded occurrence. Preserve the current `source_excerpt` wording and never infer that a contributor witnessed, diagnosed, or treated anything.

- [ ] **Step 5: Protect first-release exclusions in the UI**

For a shared profile, hide/disable the Period tab and attachment upload/edit controls, omit the access-management link unless role is owner, and show an owner-named empty state. Do not alter Journal, Planner, bell, Telegram, Settings, or companion rail data paths.

- [ ] **Step 6: Run focused frontend checks**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthIssuesTab.test.tsx src/__tests__/pages/WholeHealth.test.tsx src/__tests__/components/HealthProfileSelector.test.tsx && npm run lint && npm run build`

Expected: PASS; both self and shared views retain correct links/copy, with no contributor management actions exposed.

- [ ] **Step 7: Commit the shared health surface**

```bash
git add frontend/src/pages frontend/src/components frontend/src/hooks frontend/src/api/health.ts frontend/src/types/health.ts frontend/src/__tests__
git commit -m "feat: show shared health records and authors"
```

## Task 5: Verify real account flow and release evidence

**Files:**
- Modify only if test gaps are found: files named by the failing focused check.

**Interfaces:**
- Consumes the completed API/UI from Tasks 1–4.
- Produces browser and CI evidence for the exact pushed commit SHA.

- [ ] **Step 1: Prepare authenticated browser state**

Run: `cd backend && uv run alembic upgrade heads`

Start the backend/frontend from this checkout. Confirm the process owner/cwd and probe `/login` before using credentials from `.env.test.local`; do not print credential values.

- [ ] **Step 2: Exercise the owner and contributor flow in the browser**

With two existing test accounts: owner opens `/health/access`, invites contributor, contributor accepts, selects the owner at `/health?profile=<owner-id>`, and saves a physical observation. Owner opens `/health`, verifies `Added by <contributor>`, then changes the role to viewer and verifies the contributor no longer has the quick-log action. Finally revoke access and verify a direct shared-profile URL no longer returns data.

- [ ] **Step 3: Check adjacent and excluded surfaces**

At desktop and `390x844`, inspect console/network errors, shared and empty states, a self-owned `/fitness?tab=issues`, and `/health/visit-brief?domain=combined`. Verify shared profile selection does not change the user’s Journal/Planner context and that the shared period/attachment controls are absent.

- [ ] **Step 4: Run final local checks**

Run: `cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_occurrences.py tests/domains/test_health_merges.py -v && uv run ruff check . && uv run ruff format .`

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthIssuesTab.test.tsx src/__tests__/pages/WholeHealth.test.tsx src/__tests__/components/HealthAccessPanel.test.tsx src/__tests__/contexts/HealthProfileContext.test.tsx && npm run lint && npm run build`

Expected: PASS before publishing.

- [ ] **Step 5: Commit any verification fixes and publish**

```bash
git add <only files changed by verification fixes>
git commit -m "fix: complete shared health profile verification"
git push origin HEAD
```

Inspect the CI run for the pushed SHA and then its deploy result. Report browser checks, local checks, exact-SHA CI, and deploy separately; an in-progress or queued run is not success.

## Plan self-review

- Spec coverage: Tasks 1–2 cover ownership, invitations, roles, API authorization, attribution, AI boundary, and denial behavior. Tasks 3–4 cover owner management, acceptance, explicit profile selection, UI permissions, factual wording, and first-release exclusions. Task 5 covers required migration, browser, CI, and deploy evidence.
- Scope: excluded period, attachment, Journal, Telegram, notification, ownership-transfer, household, and clinician-link behavior are explicitly prevented rather than silently broadened.
- Type consistency: all routes/services use `profile_user_id`, `recorded_by_user_id`, `HealthProfileAccess`, and the same role/action names introduced in Task 1.
