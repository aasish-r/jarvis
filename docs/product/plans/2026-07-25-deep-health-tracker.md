# Deep Health Tracker V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add trustworthy physical and mental issue capture, journal confirmation, reversible issue merging, menstrual bleeding context, occurrence images, separate histories, and deterministic printable visit briefs.

**Architecture:** Add one dedicated `health` backend domain and reuse the existing journal extraction, suggestion review, profile, upload, signed-view, lightbox, and page shells. Freeze persistence and API contracts first, then let backend workstreams build separate modules in parallel; after backend integration, freeze the frontend client and let the Physical, Mental, journal-review, and visit-brief surfaces build in parallel. One integration agent owns shared router, navigation, validation-flow, and final browser verification files.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, Alembic, Pydantic v2, pytest, React 19, TypeScript 6, TanStack Query 5, Tailwind CSS 4, Vitest, existing GCS signed-upload helpers.

## Global Constraints

- Physical and Mental histories remain separate; there is no combined health page, history, or endpoint.
- Health records are patient-reported facts. Do not diagnose, infer causes, recommend treatment, interpret images, or introduce medical terminology/coding.
- Journal extraction creates pending health suggestions only. A `HealthOccurrence` is created only by explicit health confirmation.
- Direct quick logs create an occurrence immediately and never create a suggestion.
- Only case folding and whitespace normalization may auto-attach an existing issue. Fuzzy matching may be displayed but never auto-attaches or auto-merges.
- Severity/intensity is optional and must be an integer from `1` through `10`; blank means “not recorded.”
- Categories are fixed V1 assignment choices, not a user-created taxonomy.
- Physical categories are exactly: `Pain`, `Digestive`, `Breathing`, `Skin`, `Neurological`, `Sleep and energy`, `Reproductive and period`, `Other`.
- Mental categories are exactly: `Anxiety and stress`, `Mood and emotions`, `Sleep`, `Energy and motivation`, `Attention and thought`, `Other`.
- Bleeding flow values are exactly: `spotting`, `light`, `medium`, `heavy`; “No bleeding” deletes the date’s row.
- Period controls are available only when `UserProfile.sex_at_birth == "female"`. Previously stored bleed rows may still contribute factual overlap if the profile later changes.
- Counts use user-local calendar dates, collapse multiple reports on one date, expand explicit ranges inclusively, and call adjacent covered dates an “observed run,” never an episode.
- Merge operations preserve original occurrence ownership and every occurrence payload. Cross-domain merges, cycles, self-merges, and merges into an already-merged source are rejected.
- Period overlap is computed when reading history or generating a brief and is never stored on an occurrence.
- Images use the existing `CommentAttachment` upload/finalize/view row and `comments.storage` GCS helpers. Do not add another object store, upload transport, thumbnail implementation, or image-analysis path.
- Visit briefs are deterministic, domain-specific, editable snapshots. They create no doctor record, send nothing externally, and include images only by explicit attachment ID.
- Every read and mutation is scoped by authenticated `user_id`; attachment claims additionally require a finalized, detached attachment owned by that user.
- No charting dependency or other new dependency is allowed.
- Before every commit, run both required lint gates exactly:

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
```

## Locked V1 Decisions

- The direct quick-log sentence is the canonical issue display name/phrase. “More details” holds notes and other occurrence fields; no hidden LLM names direct logs.
- A direct log without a selected category uses `Other`.
- Occurrence time is stored as optional `time_of_day`; duration is optional lossless `duration_text`, because values such as “four days” and “since lunch” must not be guessed into minutes.
- Issue aliases use rows with merge provenance, not an untraceable JSON list.
- Empty issues are retained for reversibility but omitted from normal history until they have an occurrence in the selected range.
- Active merges are reversed newest-first for a destination. This keeps canonical-name/category restoration deterministic without adding a general event-sourcing system.
- The existing comment attachment row remains the uploaded object record. `HealthOccurrenceAttachment` is a one-to-one ownership link with health-only caption/body-area metadata.
- A visit brief stores deterministic editable `content_text`. Updating configuration does not overwrite edits; `POST /api/health/briefs/{id}/regenerate` explicitly rebuilds the text.
- Summary first/latest dates and reported-day counts are clipped to the selected range. Expanded occurrence details include every occurrence that overlaps the range.
- `/fitness` becomes Physical Health with `Fitness`, `Issues`, and conditional `Period` tabs. The stale Physical/Mental switch is removed. `/mental-health` remains separate with `Focus` and `Issues`.

## Frozen Shared Interfaces

```python
HealthDomain = Literal["physical", "mental"]
HealthSourceType = Literal["direct", "journal"]


def normalize_issue_name(value: str) -> str:
    return " ".join(value.casefold().split())


def covered_dates(
    start_date: date,
    end_date: date | None,
    *,
    clip_from: date,
    clip_to: date,
) -> set[date]:
    final_date = end_date or start_date
    first = max(start_date, clip_from)
    last = min(final_date, clip_to)
    if first > last:
        return set()
    return {first + timedelta(days=offset) for offset in range((last - first).days + 1)}


async def find_exact_issue(
    db: AsyncSession,
    user_id: str,
    domain: HealthDomain,
    name: str,
) -> HealthIssue | None:
    """Match an unmerged canonical normalized name or active alias."""


async def create_occurrence(
    db: AsyncSession,
    user_id: str,
    payload: HealthOccurrenceCreate,
    *,
    source_type: HealthSourceType,
    source_journal_id: str | None = None,
    source_suggestion_id: str | None = None,
) -> HealthOccurrence:
    """The sole direct and journal occurrence materialization path."""


async def summarize_issue(
    db: AsyncSession,
    user_id: str,
    issue: HealthIssue,
    *,
    date_from: date,
    date_to: date,
) -> HealthIssueSummary:
    """Build the range-clipped report-day, run, excerpt, image, and overlap view."""


async def period_overlap(
    db: AsyncSession,
    user_id: str,
    dates: set[date],
) -> PeriodOverlap:
    """Read current bleed rows and return factual overlap counts."""
```

Frontend contracts live in `frontend/src/types/health.ts`, not the already-large `types/api.ts`. All health query keys start with `["health"]`.

## File Ownership and Parallel Waves

Agents work in isolated worktrees. The orchestrator merges each reviewed task commit into the integration branch; agents never commit into the same checkout concurrently.

```text
Wave 0:
  Task 1 backend persistence and contracts

Wave 1 after Task 1 merges:
  Task 2 occurrences/history ─┐
  Task 3 merges               ├─ run in parallel
  Task 4 period               │
  Task 5 attachments          │
  Task 6 journal confirmation │
  Task 7 visit briefs         ┘

Wave 1 integration:
  Task 8 backend routing and cross-domain verification

Wave 2:
  Task 9 shared frontend health contract and Issues UI

Wave 3 after Task 9 merges:
  Task 10 Physical/Period page ─┐
  Task 11 Mental page           ├─ run in parallel
  Task 12 journal review UI     │
  Task 13 visit brief/print UI  ┘

Wave 4:
  Task 14 shell integration, full verification, browser walkthrough
```

Only the named task owner edits its files. Task 8 alone owns `backend/app/main.py` and `backend/app/domains/health/router.py`. Task 14 alone owns `frontend/src/App.tsx`, `frontend/src/components/AppShell.tsx`, `frontend/src/components/TopNav.tsx`, `frontend/src/index.css`, and `scripts/validate/flows.json`.

---

### Task 1: Backend Persistence and Contract Foundation

**Files:**
- Create: `backend/alembic/versions/2026_07_25_deep_health_tracker.py`
- Create: `backend/app/domains/health/__init__.py`
- Create: `backend/app/domains/health/constants.py`
- Create: `backend/app/domains/health/models.py`
- Create: `backend/app/domains/health/schemas.py`
- Modify: `backend/tests/conftest.py`
- Modify: `backend/alembic/env.py`
- Test: `backend/tests/domains/test_health_models.py`
- Test: `backend/tests/domains/test_health_migration.py`

**Interfaces:**
- Produces SQLAlchemy models `HealthIssue`, `HealthIssueAlias`, `HealthOccurrence`, `HealthIssueMerge`, `HealthOccurrenceAttachment`, `MenstrualBleedDay`, and `VisitBrief`.
- Produces the constants, Pydantic DTOs, and validation used unchanged by Tasks 2–13.
- Migration `down_revision` is `2026_07_09_user_settings_telegram_chat_unique`, the verified current head.

- [ ] **Step 1: Write failing model and validation tests**

Create tests that instantiate the exact DTOs and assert:

```python
def test_health_occurrence_rejects_invalid_range():
    with pytest.raises(ValidationError):
        HealthOccurrenceCreate(
            domain="physical",
            issue_name="Headache",
            category="Pain",
            start_date=date(2026, 7, 25),
            end_date=date(2026, 7, 24),
        )


def test_health_occurrence_rejects_wrong_domain_category():
    with pytest.raises(ValidationError):
        HealthOccurrenceCreate(
            domain="mental",
            issue_name="Anxiety",
            category="Pain",
            start_date=date(2026, 7, 25),
        )


def test_health_occurrence_accepts_blank_optional_fields():
    payload = HealthOccurrenceCreate(
        domain="mental",
        issue_name="Anxiety",
        category="Anxiety and stress",
        start_date=date(2026, 7, 25),
    )
    assert payload.severity is None
    assert payload.duration_text is None
    assert payload.attachment_ids == []
```

The migration test upgrades a temporary database to head and asserts all seven tables exist, the health migration is the sole Alembic head, and `health_occurrences.source_suggestion_id` is unique.

- [ ] **Step 2: Run the tests and verify the missing module/migration failure**

```bash
cd backend
uv run pytest tests/domains/test_health_models.py tests/domains/test_health_migration.py -q
```

Expected: collection fails because `app.domains.health` and the health migration do not exist.

- [ ] **Step 3: Add exact constants and normalization**

`constants.py` defines the two domain literals, source literals, flow literal, category tuples, category-by-domain mapping, and:

```python
def normalize_issue_name(value: str) -> str:
    normalized = " ".join(value.casefold().split())
    if not normalized:
        raise ValueError("Issue name is required")
    return normalized
```

- [ ] **Step 4: Add the persistence model**

Use UUID string primary keys and the existing `Base`. Required columns:

- `health_issues`: `user_id`, `domain`, `display_name`, `normalized_name`, `primary_category`, `merged_into_id`, timestamps.
- `health_issue_aliases`: `user_id`, `domain`, `issue_id`, optional `merge_id`, `display_name`, `normalized_name`, timestamp.
- `health_occurrences`: `user_id`, `issue_id`, `start_date`, `end_date`, `time_of_day`, `duration_text`, `severity`, `body_area`, `impact`, `accompanying`, `user_context`, `things_tried`, `reported_response`, `note`, `source_type`, `source_journal_id`, `source_suggestion_id`, `source_excerpt`, timestamps.
- `health_issue_merges`: `user_id`, `source_issue_id`, `destination_issue_id`, destination name/normalized-name/category snapshots, `created_at`, `reversed_at`.
- `health_occurrence_attachments`: `occurrence_id`, unique `attachment_id` referencing `comment_attachments.id`, optional `caption`, optional `body_area_note`, timestamp.
- `menstrual_bleed_days`: `user_id`, `date`, `flow`, `note`, timestamps, unique `(user_id, date)`.
- `visit_briefs`: `user_id`, `domain`, `title`, `appointment_date`, `date_from`, `date_to`, JSON `issue_ids`, booleans for period/interventions/excerpts, JSON `image_attachment_ids`, `help_note`, `content_text`, timestamps.

Add database checks for domain, source type, flow, severity range, and `end_date >= start_date`. Add indexes for `(user_id, domain, normalized_name)`, occurrence history lookup, bleed-day range lookup, and brief listing.

- [ ] **Step 5: Add complete Pydantic contracts**

Define and validate:

- `HealthOccurrenceCreate`, `HealthOccurrenceUpdate`, `HealthOccurrenceResponse`
- `HealthAttachmentResponse`
- `HealthIssueResponse`, `HealthIssuePatch`, `HealthIssueSummary`, `HealthIssueDetail`
- `HealthMergeCandidate`, `HealthMergeRequest`, `HealthMergeResponse`
- `BleedDayUpsert`, `BleedDayResponse`, `PeriodOverlap`
- `HealthSuggestionConfirmRequest`
- `VisitBriefCreate`, `VisitBriefUpdate`, `VisitBriefResponse`

`HealthOccurrenceCreate` requires either `issue_id` or `issue_name`; it rejects a payload with neither, rejects conflicting issue/domain data at service time, defaults category to `Other`, and keeps every optional field nullable. `VisitBriefCreate` requires at least one issue ID and a valid range.

- [ ] **Step 6: Register model metadata and verify the migration**

Add `app.domains.health.models` imports to `backend/tests/conftest.py` and `backend/alembic/env.py`.

```bash
cd backend
uv run alembic upgrade head
uv run alembic heads
uv run pytest tests/domains/test_health_models.py tests/domains/test_health_migration.py -q
```

Expected: one head named by the new migration and all focused tests pass.

- [ ] **Step 7: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/alembic/versions/2026_07_25_deep_health_tracker.py backend/app/domains/health backend/tests/conftest.py backend/alembic/env.py backend/tests/domains/test_health_models.py backend/tests/domains/test_health_migration.py
git commit -m "feat: add deep health data contracts"
```

---

### Task 2: Direct Occurrences, Exact Matching, and Issue History

**Files:**
- Create: `backend/app/domains/health/occurrences.py`
- Create: `backend/app/domains/health/occurrence_router.py`
- Test: `backend/tests/domains/test_health_occurrences.py`
- Test: `backend/tests/domains/test_health_history.py`

**Interfaces:**
- Produces `find_exact_issue`, `create_occurrence`, `covered_dates`, `observed_runs`, `summarize_issue`, and domain-scoped history/detail operations.
- Produces routes under `/api/health`: create/patch/delete occurrence, patch issue, exact matches, histories, and issue detail.
- Task 3, Task 6, and Task 7 consume these service functions unchanged.

- [ ] **Step 1: Write failing service/API tests**

Cover these named behaviors:

```python
async def test_direct_log_creates_issue_and_occurrence(client, auth_headers):
    response = await client.post(
        "/api/health/occurrences",
        headers=auth_headers,
        json={
            "domain": "physical",
            "issue_name": "  Swollen   legs ",
            "category": "Other",
            "start_date": "2026-07-25",
            "severity": 6,
        },
    )
    assert response.status_code == 201
    assert response.json()["issue"]["display_name"] == "Swollen legs"
    assert response.json()["occurrence"]["source_type"] == "direct"


async def test_exact_case_whitespace_match_auto_attaches(client, auth_headers):
    first = await create_direct_issue(client, auth_headers, "Swollen legs")
    second = await create_direct_issue(client, auth_headers, " swollen   LEGS ")
    assert second["issue"]["id"] == first["issue"]["id"]


async def test_same_day_occurrences_count_once_but_remain_visible(client, auth_headers):
    issue_id = await seed_two_same_day_occurrences(client, auth_headers)
    summary = await get_summary(client, auth_headers, issue_id)
    detail = await get_detail(client, auth_headers, issue_id)
    assert summary["reported_day_count"] == 1
    assert len(detail["occurrences"]) == 2
```

Also test alias matching, no substring/fuzzy auto-attachment, range clipping, adjacent observed runs, domain/category filters, issue category/name patching, user isolation, invalid ownership, and delete retaining the issue identity while removing it from normal history.

- [ ] **Step 2: Run tests and verify route/service failures**

```bash
cd backend
uv run pytest tests/domains/test_health_occurrences.py tests/domains/test_health_history.py -q
```

Expected: missing `occurrences.py` and `404` responses.

- [ ] **Step 3: Implement the single occurrence materializer**

`create_occurrence()`:

1. Validates `issue_id` belongs to `user_id`, has the requested domain, and is not merged; otherwise resolves exact canonical/alias match using `normalize_issue_name`.
2. Creates a new issue only when there is no exact match.
3. Uses `Other` if a direct request omits category.
4. Persists the source journal/suggestion fields only for `source_type="journal"`.
5. Returns an existing occurrence when `source_suggestion_id` already exists for that user.
6. Flushes the text occurrence independently of the upload transport. Task 8 wires Task 5’s `claim_attachments()` into the route for successfully finalized attachment IDs.

Do not add a fuzzy library. The match endpoint returns only exact canonical/alias matches in V1.

- [ ] **Step 4: Implement history calculations with standard-library dates**

`covered_dates()` uses inclusive `date + timedelta`. `observed_runs()` sorts unique covered dates and returns runs of at least two days:

```python
class ObservedRun(NamedTuple):
    start_date: date
    end_date: date
    day_count: int
```

`summarize_issue()` resolves occurrences belonging to the issue plus currently merged sources, clips dates to the requested range, uses a `set[date]` for counts, and calls Task 4’s `period_overlap()` when available. It never mutates stored occurrence rows.

- [ ] **Step 5: Add occurrence and history routes**

Implement:

```text
POST   /api/health/occurrences
PATCH  /api/health/occurrences/{occurrence_id}
DELETE /api/health/occurrences/{occurrence_id}
PATCH  /api/health/issues/{issue_id}
GET    /api/health/issues/match?domain=&name=
GET    /api/health/issues?domain=&date_from=&date_to=&category=
GET    /api/health/issues/{issue_id}?date_from=&date_to=
```

Return `404` for another user’s rows, `409` for attempts to write through a merged source, and `422` for invalid domain/category/date payloads.

- [ ] **Step 6: Verify focused behavior**

```bash
cd backend
uv run pytest tests/domains/test_health_occurrences.py tests/domains/test_health_history.py -q
```

Expected: all focused tests pass.

- [ ] **Step 7: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/app/domains/health/occurrences.py backend/app/domains/health/occurrence_router.py backend/tests/domains/test_health_occurrences.py backend/tests/domains/test_health_history.py
git commit -m "feat: add health issue history"
```

---

### Task 3: Reversible Same-Domain Issue Merges

**Files:**
- Create: `backend/app/domains/health/merges.py`
- Create: `backend/app/domains/health/merge_router.py`
- Test: `backend/tests/domains/test_health_merges.py`

**Interfaces:**
- Consumes `summarize_issue()` for candidate facts.
- Produces `list_merge_candidates`, `merge_issues`, and `reverse_merge`.
- Occurrence `issue_id` values are never rewritten.

- [ ] **Step 1: Write failing merge tests**

Test:

```python
async def test_merge_preserves_occurrence_issue_ids_and_adds_alias(db, user_id):
    source, destination, source_occurrence = await seed_merge_pair(db, user_id)
    merge = await merge_issues(
        db,
        user_id,
        source.id,
        destination.id,
        canonical_name="Headache",
        primary_category="Pain",
    )
    assert source_occurrence.issue_id == source.id
    assert source.merged_into_id == destination.id
    assert await find_exact_issue(db, user_id, "physical", source.display_name) == destination
    assert merge.reversed_at is None


async def test_reverse_restores_destination_and_source(db, user_id):
    merge = await seed_active_merge(db, user_id)
    await reverse_merge(db, user_id, merge.id)
    assert merge.source_issue.merged_into_id is None
    assert merge.destination_issue.display_name == merge.destination_name_before
    assert merge.reversed_at is not None
```

Also reject cross-domain, self, cycle, non-root source/destination, another user’s rows, and out-of-order reversal. Assert same-day counts remain unique and both same-day occurrences remain visible.

- [ ] **Step 2: Run tests and verify the missing merge service**

```bash
cd backend
uv run pytest tests/domains/test_health_merges.py -q
```

- [ ] **Step 3: Implement candidate comparison**

`list_merge_candidates()` returns unmerged issues from the same domain only, excluding the source. Each candidate includes category, first/latest range-clipped report date, unique reported-day count, and up to three recent excerpts.

- [ ] **Step 4: Implement transactional merge**

Within the caller’s transaction:

1. Load both user-owned rows.
2. Reject invalid domain/root/cycle states.
3. Snapshot the destination canonical name, normalized name, and category in `HealthIssueMerge`.
4. Set the selected canonical name/category on the destination after checking canonical and alias collisions.
5. Add the source’s old display name as a `HealthIssueAlias` pointing to the destination with `merge_id`.
6. Set `source.merged_into_id = destination.id`.
7. Flush without changing occurrences.

- [ ] **Step 5: Implement newest-first reversal**

Reject reversal when a newer active merge targets the same destination. Delete only aliases carrying this `merge_id`, restore the destination snapshot, clear the source’s `merged_into_id`, set `reversed_at`, and leave occurrences untouched.

- [ ] **Step 6: Add routes and verify**

```text
GET  /api/health/issues/{issue_id}/merge-candidates?date_from=&date_to=
POST /api/health/issues/{issue_id}/merge
POST /api/health/merges/{merge_id}/reverse
```

```bash
cd backend
uv run pytest tests/domains/test_health_merges.py tests/domains/test_health_history.py -q
```

- [ ] **Step 7: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/app/domains/health/merges.py backend/app/domains/health/merge_router.py backend/tests/domains/test_health_merges.py
git commit -m "feat: add reversible health issue merges"
```

---

### Task 4: Menstrual Bleed Days and Read-Time Overlap

**Files:**
- Create: `backend/app/domains/health/periods.py`
- Create: `backend/app/domains/health/period_router.py`
- Test: `backend/tests/domains/test_health_periods.py`

**Interfaces:**
- Produces `list_bleed_days`, `upsert_bleed_day`, `delete_bleed_day`, and `period_overlap`.
- History and brief code call `period_overlap()`; no overlap column is added.

- [ ] **Step 1: Write failing period tests**

Cover add/change/remove, past dates, notes, invalid flow, female profile requirement, user isolation, and:

```python
async def test_period_correction_recalculates_overlap(db, female_user):
    dates = {date(2026, 7, 20), date(2026, 7, 21), date(2026, 7, 22)}
    await upsert_bleed_day(
        db,
        female_user.id,
        BleedDayUpsert(date=date(2026, 7, 21), flow="medium"),
    )
    assert (await period_overlap(db, female_user.id, dates)).overlap_days == 1
    await delete_bleed_day(db, female_user.id, date(2026, 7, 21))
    assert (await period_overlap(db, female_user.id, dates)).overlap_days == 0
```

- [ ] **Step 2: Run tests and verify failure**

```bash
cd backend
uv run pytest tests/domains/test_health_periods.py -q
```

- [ ] **Step 3: Implement profile-gated period mutations**

Load `UserProfile` by user ID. Direct list/upsert/delete period routes return `403` unless `sex_at_birth == "female"`. `period_overlap()` does not apply that gate; it reads any already-recorded rows so historical facts do not disappear after a profile edit.

- [ ] **Step 4: Implement read-time overlap**

For an empty date set return zeroes without querying. Otherwise query the user’s bleed rows whose date is in the covered set and return:

```python
PeriodOverlap(
    reported_days=len(dates),
    overlap_days=len(overlap_dates),
    overlap_dates=sorted(overlap_dates),
)
```

- [ ] **Step 5: Add routes and verify**

```text
GET    /api/health/period?date_from=&date_to=
PUT    /api/health/period/{date}
DELETE /api/health/period/{date}
```

```bash
cd backend
uv run pytest tests/domains/test_health_periods.py tests/domains/test_health_history.py -q
```

- [ ] **Step 6: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/app/domains/health/periods.py backend/app/domains/health/period_router.py backend/tests/domains/test_health_periods.py
git commit -m "feat: add period overlap tracking"
```

---

### Task 5: Occurrence Attachment Ownership on the Existing Upload Path

**Files:**
- Create: `backend/app/domains/health/attachments.py`
- Modify: `backend/app/domains/comments/service.py`
- Test: `backend/tests/domains/test_health_attachments.py`
- Test: `backend/tests/domains/test_comments_service.py`

**Interfaces:**
- Reuses existing `/api/comments/attachments/sign-upload`, finalize, and view-url endpoints unchanged.
- Produces `claim_attachments`, `update_attachment_metadata`, and `delete_occurrence_attachments`.
- Task 2 calls these functions from occurrence create/update/delete.

- [ ] **Step 1: Write failing ownership tests**

Assert:

- Only `uploaded=True`, `comment_id IS NULL`, same-user attachments can be claimed.
- `HealthOccurrenceAttachment.attachment_id` prevents two occurrence claims.
- Comment creation cannot claim an attachment already linked to health.
- Health claim cannot take a comment-owned attachment.
- Caption/body-area note updates are user-scoped.
- Occurrence deletion calls `comments.storage.delete_object`, removes the link, and removes the `CommentAttachment` row.
- A storage deletion failure is logged while database cleanup still completes.

- [ ] **Step 2: Run focused tests and verify failure**

```bash
cd backend
uv run pytest tests/domains/test_health_attachments.py tests/domains/test_comments_service.py -q
```

- [ ] **Step 3: Implement health claims without another upload system**

`claim_attachments()` selects attachment rows with the required owner/finalized/detached predicates and rejects an incomplete set. It creates one `HealthOccurrenceAttachment` link per ID. It does not copy bytes, URLs, dimensions, or MIME metadata.

- [ ] **Step 4: Protect the existing comment claim path**

Update `create_comment()` so its attachment query also excludes IDs present in `health_occurrence_attachments`. Keep all existing comment behavior and endpoints intact.

- [ ] **Step 5: Implement safe deletion and the Task 8 integration contract**

Load health links and attachment rows by occurrence and user. For each object, call the existing `storage.delete_object()` best-effort, then delete the link and attachment row in the database transaction.

Task 8 will call `claim_attachments()` after the text occurrence flush and `delete_occurrence_attachments()` before deleting an occurrence. This task tests those functions directly so it does not edit Task 2’s files in parallel.

- [ ] **Step 6: Verify both ownership systems**

```bash
cd backend
uv run pytest tests/domains/test_health_attachments.py tests/domains/test_comments_service.py tests/domains/test_comments_router.py -q
```

- [ ] **Step 7: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/app/domains/health/attachments.py backend/app/domains/comments/service.py backend/tests/domains/test_health_attachments.py backend/tests/domains/test_comments_service.py
git commit -m "feat: link uploads to health occurrences"
```

---

### Task 6: Journal Health Extraction and Explicit Confirmation

**Files:**
- Create: `backend/app/domains/health/journal.py`
- Create: `backend/app/domains/health/suggestion_router.py`
- Modify: `backend/app/ai/schemas.py`
- Modify: `backend/app/ai/prompts.py`
- Test: `backend/tests/domains/test_health_journal.py`
- Test: `backend/tests/domains/test_journal.py`
- Test: `backend/tests/domains/test_suggestions.py`

**Interfaces:**
- Adds suggestion types `physical_health_issue` and `mental_health_issue`.
- Produces `confirm_health_suggestion()` and `POST /api/health/suggestions/{id}/confirm`.
- Calls Task 2’s `create_occurrence()` with source type `journal`.
- Does not add a second extraction engine or change confirmed history during re-extraction.

- [ ] **Step 1: Write failing extraction and confirmation tests**

Test a journal entry containing physical and mental observations. Mock extraction to return both health suggestion types and assert:

```python
assert await count_health_occurrences(db, user_id) == 0
assert {item["type"] for item in suggestions} == {
    "physical_health_issue",
    "mental_health_issue",
}
assert suggestions[0]["input_source_id"] == journal_source_id
```

Confirm one suggestion with edited structured details and assert one occurrence with `source_type == "journal"`, source journal ID, source suggestion ID, and preserved excerpt. Confirm it again and assert the same occurrence ID is returned. Re-extract after confirmation and assert the occurrence is unchanged.

- [ ] **Step 2: Run focused tests and verify failure**

```bash
cd backend
uv run pytest tests/domains/test_health_journal.py tests/domains/test_journal.py tests/domains/test_suggestions.py -q
```

- [ ] **Step 3: Extend triage and extraction schemas**

Add `has_physical_health_issues` and `has_mental_health_issues` to `TriageResult`. Keep `ExtractedItem` as the result shape; health fields live in `parsed_data`:

```python
{
    "domain": "physical",
    "issue_name": "Swollen legs",
    "category": "Other",
    "start_date": "2026-07-25",
    "end_date": None,
    "time_of_day": None,
    "duration_text": None,
    "severity": None,
    "body_area": "legs",
    "impact": None,
    "accompanying": None,
    "user_context": "after trekking",
    "things_tried": None,
    "reported_response": None,
    "note": None,
    "source_excerpt": "my legs were swollen after trekking"
}
```

- [ ] **Step 4: Extend the existing prompt conservatively**

The prompt must:

- Extract physical and mental issue observations separately from fitness/mood activity logs.
- Use only the stated date/range and fields.
- Preserve a verbatim short source excerpt.
- Leave unstated fields null.
- Never diagnose, infer cause, recommend treatment, or interpret images.
- Emit no health suggestion for a pure workout, nutrition, focus session, or generic transient adjective without an issue observation.

- [ ] **Step 5: Implement explicit structured confirmation**

`confirm_health_suggestion()`:

1. Loads a pending health suggestion by user ID.
2. Validates the request domain matches the suggestion type.
3. Uses the edited request fields, not another LLM reparse; if `start_date` was not explicitly extracted, it uses the linked `InputSource.date`.
4. Calls `create_occurrence()` with the suggestion and journal IDs.
5. Marks the suggestion approved only after the occurrence flush succeeds.
6. Returns the same occurrence for a repeated request by source-suggestion uniqueness.

Merge choice is expressed by `issue_id` in `HealthSuggestionConfirmRequest`; creating a new issue uses `issue_name`.

- [ ] **Step 6: Verify preservation and regression coverage**

```bash
cd backend
uv run pytest tests/domains/test_health_journal.py tests/domains/test_journal.py tests/domains/test_suggestions.py tests/test_extraction.py -q
```

- [ ] **Step 7: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/app/domains/health/journal.py backend/app/domains/health/suggestion_router.py backend/app/ai/schemas.py backend/app/ai/prompts.py backend/tests/domains/test_health_journal.py backend/tests/domains/test_journal.py backend/tests/domains/test_suggestions.py
git commit -m "feat: extract confirmable health issues"
```

---

### Task 7: Deterministic Editable Visit Briefs

**Files:**
- Create: `backend/app/domains/health/briefs.py`
- Create: `backend/app/domains/health/brief_router.py`
- Test: `backend/tests/domains/test_health_briefs.py`

**Interfaces:**
- Consumes Task 2 summaries, Task 4 overlap, and Task 5 attachment ownership.
- Produces create/list/get/update/regenerate brief operations.
- `content_text` is deterministic plain text; selected image IDs remain structured and signed only when read by the browser.

- [ ] **Step 1: Write failing brief tests**

Test:

- Physical and mental issues cannot be mixed.
- Another user’s issue/image IDs are rejected.
- Only explicitly selected excerpts and images are included.
- Period overlap and interventions are omitted when their flags are false.
- The output includes “Patient-reported,” the selected date range, first/latest dates, unique reported-day count, observed runs, only-recorded rating range, missing-data note, and under-reporting disclosure.
- Updating `content_text` persists user edits.
- Updating config does not overwrite edited content.
- Regenerate replaces content deterministically from current records.
- A corrected bleed day changes regenerated overlap.

- [ ] **Step 2: Run tests and verify failure**

```bash
cd backend
uv run pytest tests/domains/test_health_briefs.py -q
```

- [ ] **Step 3: Implement deterministic text assembly**

Use ordinary string/list assembly. For each selected issue, append:

```text
<Issue name> — <category>
First reported: <date>
Latest reported: <date>
Reported on <N> unique day(s)
Observed run: <start> to <end> (<N> days)
Recorded severity/intensity: <min>–<max>
Accompanying symptoms or feelings: <recorded values>
Things tried and reported response: <recorded values>
Period overlap: <overlap> of <reported> reported days overlapped with recorded bleeding
Selected journal excerpts:
- <date>: <excerpt>
```

Omit a line when its data was not recorded, then add one brief-level missing-data note. Never generate causal wording.

- [ ] **Step 4: Validate and persist configuration**

Load selected issues and attachments by authenticated user and requested domain. Require every selected image to belong to an occurrence under a selected issue and include images only when its ID appears in `image_attachment_ids`.

- [ ] **Step 5: Add routes**

```text
POST  /api/health/briefs
GET   /api/health/briefs?domain=
GET   /api/health/briefs/{brief_id}
PATCH /api/health/briefs/{brief_id}
POST  /api/health/briefs/{brief_id}/regenerate
```

- [ ] **Step 6: Verify**

```bash
cd backend
uv run pytest tests/domains/test_health_briefs.py tests/domains/test_health_history.py tests/domains/test_health_periods.py tests/domains/test_health_attachments.py -q
```

- [ ] **Step 7: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/app/domains/health/briefs.py backend/app/domains/health/brief_router.py backend/tests/domains/test_health_briefs.py
git commit -m "feat: add deterministic visit briefs"
```

---

### Task 8: Backend Router Integration and Contract Gate

**Files:**
- Create: `backend/app/domains/health/router.py`
- Modify: `backend/app/domains/health/occurrences.py`
- Modify: `backend/app/domains/health/occurrence_router.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/domains/test_health_api.py`

**Interfaces:**
- Aggregates every health subrouter under the existing FastAPI app.
- Freezes the JSON contract consumed by `frontend/src/api/health.ts`.
- This agent resolves merge conflicts from Tasks 2–7; no feature agent edits shared router registration.

- [ ] **Step 1: Merge reviewed Task 2–7 commits into the integration worktree**

Merge one commit at a time. Resolve only genuine import/interface differences against the Frozen Shared Interfaces. If two tasks changed the same function signature, make callers conform to the frozen signature.

- [ ] **Step 2: Write an authenticated end-to-end API test**

The test registers a female-profile user and exercises:

1. Direct physical occurrence with finalized attachment.
2. Direct mental occurrence.
3. Separate history queries with no cross-domain leakage.
4. Merge and reversal.
5. Add/change/delete bleed day and observe overlap changes.
6. Confirm a health suggestion exactly once.
7. Create, edit, and regenerate a physical visit brief.
8. A second user cannot read any created record or attachment.

- [ ] **Step 3: Register the aggregate router**

`health/router.py` includes the occurrence, merge, period, suggestion, and brief routers. `backend/app/main.py` imports and includes this aggregate once.

- [ ] **Step 4: Wire attachment ownership into the occurrence transaction**

For non-empty `attachment_ids`, call `claim_attachments()` after the occurrence has an ID. Before deleting an occurrence, call `delete_occurrence_attachments()`. A browser-side upload failure never reaches this route because Task 9 omits failed IDs; an invalid claimed ID returns a scoped validation error and retains the quick-log form for retry.

- [ ] **Step 5: Run migration and focused API gate**

```bash
cd backend
uv run alembic upgrade head
uv run alembic heads
uv run pytest tests/domains/test_health_*.py -q
```

Expected: one Alembic head and all health tests pass.

- [ ] **Step 6: Run backend regression suite**

```bash
cd backend
uv run pytest
```

Expected: full backend suite passes.

- [ ] **Step 7: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add backend/app/domains/health/router.py backend/app/domains/health/occurrences.py backend/app/domains/health/occurrence_router.py backend/app/main.py backend/tests/domains/test_health_api.py
git commit -m "feat: integrate deep health API"
```

---

### Task 9: Frontend Health Contract and Shared Issues UI

**Files:**
- Create: `frontend/src/types/health.ts`
- Create: `frontend/src/api/health.ts`
- Create: `frontend/src/hooks/useHealthIssues.ts`
- Create: `frontend/src/components/HealthIssuesTab.tsx`
- Create: `frontend/src/components/HealthQuickLog.tsx`
- Create: `frontend/src/components/HealthIssueCard.tsx`
- Create: `frontend/src/components/HealthOccurrenceEditor.tsx`
- Create: `frontend/src/components/HealthMergeDialog.tsx`
- Test: `frontend/src/__tests__/components/HealthQuickLog.test.tsx`
- Test: `frontend/src/__tests__/components/HealthIssueCard.test.tsx`
- Test: `frontend/src/__tests__/components/HealthMergeDialog.test.tsx`
- Test: `frontend/src/__tests__/components/HealthIssuesTab.test.tsx`

**Interfaces:**
- Produces the exact types and API functions listed in the frontend reconnaissance section below.
- Produces `<HealthIssuesTab domain="physical" />` and `<HealthIssuesTab domain="mental" />`.
- Links “Prepare visit brief” to `/health/visit-brief?domain=<domain>`.

- [ ] **Step 1: Define the isolated health client contract**

`types/health.ts` exports:

```typescript
export type HealthDomain = "physical" | "mental";
export type HealthSourceType = "direct" | "journal";
export type PeriodFlow = "spotting" | "light" | "medium" | "heavy";
```

It also exports the DTOs matching Task 8: attachments, occurrences, issue summaries/details, merge candidates/requests, bleed days, visit briefs, and health suggestion data. Keep them out of `types/api.ts`.

`api/health.ts` exports:

```text
listHealthIssues
getHealthIssue
findExactHealthIssue
createHealthOccurrence
patchHealthOccurrence
deleteHealthOccurrence
patchHealthIssue
listMergeCandidates
mergeHealthIssue
reverseHealthIssueMerge
getBleedDays
putBleedDay
deleteBleedDay
createVisitBrief
listVisitBriefs
getVisitBrief
updateVisitBrief
regenerateVisitBrief
confirmHealthSuggestion
```

- [ ] **Step 2: Write failing quick-log tests**

Assert physical/mental prompt and button copy, visible 1/10 endpoints, progressive “More details,” exact-match selection, default `Other`, and:

```typescript
it("retains entered data after save failure", async () => {
  createHealthOccurrenceMock.mockRejectedValueOnce(new Error("offline"));
  render(<HealthQuickLog domain="physical" />);
  await user.type(screen.getByLabelText("What are you noticing?"), "Swollen legs");
  await user.click(screen.getByRole("button", { name: "Save issue" }));
  expect(screen.getByDisplayValue("Swollen legs")).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn’t save");
});
```

Also test failed image upload remains retryable and does not erase text. Clear form state only after the occurrence request succeeds.

- [ ] **Step 3: Implement quick logging with existing upload helpers**

Use existing `signUpload`, `uploadFileToGcs`, and `finalizeAttachment`. Pass finalized attachment IDs in the occurrence request. Keep upload errors per file. Do not block saving the text occurrence because one optional image failed; include only successfully finalized IDs.

- [ ] **Step 4: Write and implement history card tests**

Cover date/category filters, unique-day count, latest date, observed run wording, factual period overlap, expansion showing all occurrences, explicit “not recorded” values, excerpts, attachment caption/body-area editing, `AttachmentThumb`, `AttachmentLightbox`, occurrence edit, and occurrence delete.

- [ ] **Step 5: Write and implement merge UI tests**

The dialog shows same-domain candidate category, first/latest dates, reported days, excerpts, canonical name/category selectors, final preservation explanation, and reversal. It never renders a candidate from the other domain.

- [ ] **Step 6: Compose the domain-parametrized Issues tab**

Use native `<input type="date">` controls for the compact range. Use fixed category chips. Keep a narrow single-column layout and existing warm tokens. The component renders quick log, filters, issue cards, and the brief link.

- [ ] **Step 7: Verify shared frontend**

```bash
cd frontend
npm test -- --run src/__tests__/components/HealthQuickLog.test.tsx src/__tests__/components/HealthIssueCard.test.tsx src/__tests__/components/HealthMergeDialog.test.tsx src/__tests__/components/HealthIssuesTab.test.tsx
npm run typecheck
```

- [ ] **Step 8: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add frontend/src/types/health.ts frontend/src/api/health.ts frontend/src/hooks/useHealthIssues.ts frontend/src/components/HealthIssuesTab.tsx frontend/src/components/HealthQuickLog.tsx frontend/src/components/HealthIssueCard.tsx frontend/src/components/HealthOccurrenceEditor.tsx frontend/src/components/HealthMergeDialog.tsx frontend/src/__tests__/components/HealthQuickLog.test.tsx frontend/src/__tests__/components/HealthIssueCard.test.tsx frontend/src/__tests__/components/HealthMergeDialog.test.tsx frontend/src/__tests__/components/HealthIssuesTab.test.tsx
git commit -m "feat: add shared health issues UI"
```

---

### Task 10: Physical Health Tabs and Period UI

**Files:**
- Create: `frontend/src/hooks/usePeriod.ts`
- Create: `frontend/src/components/PeriodTab.tsx`
- Modify: `frontend/src/pages/Fitness.tsx`
- Modify: `frontend/src/components/FitnessHeader.tsx`
- Test: `frontend/src/__tests__/components/PeriodTab.test.tsx`
- Test: `frontend/src/__tests__/pages/Fitness.test.tsx`
- Test: `frontend/src/__tests__/components/FitnessHeader.test.tsx`

**Interfaces:**
- Consumes Task 9’s `<HealthIssuesTab domain="physical" />`.
- Retains route `/fitness` and all current Fitness tab behavior.
- Uses `useProfile()` for Period visibility.

- [ ] **Step 1: Write failing Physical Health shell tests**

Assert the header says “Physical Health,” renders `Fitness` and `Issues`, retains existing fitness dashboard/capture when Fitness is selected, and removes the old Physical/Mental switch.

For a female profile, assert `Period` is visible. For male, other, and null profiles, assert it is absent and `?tab=period` falls back to Fitness.

- [ ] **Step 2: Write failing Period tests**

Use `DateStrip` with past navigation. Assert selecting Spotting/Light/Medium/Heavy calls PUT, changing flow replaces the date, “No bleeding” calls DELETE, note saves, and a failed request leaves the selection/note available for retry.

- [ ] **Step 3: Implement URL-backed tabs**

Use `?tab=fitness|issues|period`, defaulting to `fitness`. Preserve the existing `date` query parameter behavior inside Fitness. Do not mount fitness dashboard queries when another tab is active if avoiding them is a local one-line conditional; do not refactor existing fitness services.

- [ ] **Step 4: Implement PeriodTab**

Reuse `DateStrip`, one flow selector, optional note, and warm chips. No calendar prediction, fertility copy, charts, or future forecasts.

- [ ] **Step 5: Verify**

```bash
cd frontend
npm test -- --run src/__tests__/components/PeriodTab.test.tsx src/__tests__/pages/Fitness.test.tsx src/__tests__/components/FitnessHeader.test.tsx
npm run typecheck
```

- [ ] **Step 6: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add frontend/src/hooks/usePeriod.ts frontend/src/components/PeriodTab.tsx frontend/src/pages/Fitness.tsx frontend/src/components/FitnessHeader.tsx frontend/src/__tests__/components/PeriodTab.test.tsx frontend/src/__tests__/pages/Fitness.test.tsx frontend/src/__tests__/components/FitnessHeader.test.tsx
git commit -m "feat: add Physical Health issue and period tabs"
```

---

### Task 11: Mental Health Focus and Issues Tabs

**Files:**
- Modify: `frontend/src/pages/MentalHealth.tsx`
- Test: `frontend/src/__tests__/pages/MentalHealth.test.tsx`

**Interfaces:**
- Consumes Task 9’s `<HealthIssuesTab domain="mental" />`.
- Keeps existing `FocusCoachDashboard` unchanged.

- [ ] **Step 1: Write failing page tests**

Assert:

- The page renders `Focus` and `Issues` tabs.
- Focus is the default and renders `FocusCoachDashboard`.
- `?tab=issues` renders a mental `HealthIssuesTab`.
- Mental quick-log copy is “How are you feeling?” and “Save feeling.”
- No Physical, Period, or combined-history controls appear.

- [ ] **Step 2: Implement the thin tab shell**

Use URL search params and the same header/tab styling as the Physical page. Do not move, duplicate, or refactor `FocusCoachDashboard`.

- [ ] **Step 3: Verify**

```bash
cd frontend
npm test -- --run src/__tests__/pages/MentalHealth.test.tsx src/__tests__/components/MentalFocusDashboard.test.tsx
npm run typecheck
```

- [ ] **Step 4: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add frontend/src/pages/MentalHealth.tsx frontend/src/__tests__/pages/MentalHealth.test.tsx
git commit -m "feat: add Mental Health issues tab"
```

---

### Task 12: Health-Specific Journal Suggestion Review

**Files:**
- Create: `frontend/src/components/HealthSuggestionCard.tsx`
- Modify: `frontend/src/components/BellCard.tsx`
- Modify: `frontend/src/hooks/useSuggestions.ts`
- Test: `frontend/src/__tests__/components/HealthSuggestionCard.test.tsx`
- Test: `frontend/src/__tests__/BellCard.test.tsx`

**Interfaces:**
- Consumes Task 9’s health types/client and Task 6’s confirmation endpoint.
- Leaves generic suggestion approval behavior unchanged for every non-health type.

- [ ] **Step 1: Write failing health suggestion tests**

Assert the card renders:

- Original journal excerpt.
- Proposed issue name/category.
- Date or explicit range.
- Only extracted severity, duration, context, and related details.
- “Severity not stated” and corresponding factual missing-state labels.
- Confirm, Edit details, Merge with existing issue, and Dismiss.

Assert Confirm sends the structured payload, Merge sends selected `issue_id`, and a failure keeps edited fields in the card.

- [ ] **Step 2: Implement a type-specific BellCard branch**

For `physical_health_issue` and `mental_health_issue`, render `HealthSuggestionCard` instead of `InlineEdit` plus generic Approve. Dismiss continues to use the existing suggestion dismiss endpoint. Other suggestion types retain their current paths.

- [ ] **Step 3: Invalidate exact query keys**

After confirmation invalidate `["suggestions"]`, `["suggestionsCount"]`, and `["health"]`. Do not invalidate unrelated planner/fitness queries.

- [ ] **Step 4: Verify**

```bash
cd frontend
npm test -- --run src/__tests__/components/HealthSuggestionCard.test.tsx src/__tests__/BellCard.test.tsx src/__tests__/hooks/useApproveSuggestion.test.tsx
npm run typecheck
```

- [ ] **Step 5: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add frontend/src/components/HealthSuggestionCard.tsx frontend/src/components/BellCard.tsx frontend/src/hooks/useSuggestions.ts frontend/src/__tests__/components/HealthSuggestionCard.test.tsx frontend/src/__tests__/BellCard.test.tsx
git commit -m "feat: add health suggestion confirmation"
```

---

### Task 13: Visit Brief Builder, Editable Output, and Print Surface

**Files:**
- Create: `frontend/src/hooks/useVisitBrief.ts`
- Create: `frontend/src/pages/HealthVisitBrief.tsx`
- Create: `frontend/src/components/VisitBriefBuilder.tsx`
- Create: `frontend/src/components/VisitBriefPrint.tsx`
- Test: `frontend/src/__tests__/components/VisitBriefBuilder.test.tsx`
- Test: `frontend/src/__tests__/components/VisitBriefPrint.test.tsx`
- Test: `frontend/src/__tests__/pages/HealthVisitBrief.test.tsx`

**Interfaces:**
- Route contract is `/health/visit-brief?domain=physical|mental`.
- Consumes Task 9’s client and Task 7’s brief DTO.
- Task 14 adds the route and print CSS.

- [ ] **Step 1: Write failing builder tests**

Assert title/recipient, appointment date, native date range, same-domain issue selection, period/intervention/excerpt toggles, explicit image checkboxes, help note, and create/regenerate behavior. Period overlap is available to both domains but off unless selected.

- [ ] **Step 2: Implement builder with no doctor subsystem**

The title is plain text. Do not create doctor contacts, appointment management, share buttons, or LLM controls. Disable Create until at least one issue is selected.

- [ ] **Step 3: Write failing editable-output tests**

Assert generated `content_text` appears in a textarea, edits PATCH and persist, config changes do not overwrite the textarea, and Regenerate explicitly replaces it after confirmation.

- [ ] **Step 4: Implement print content**

`VisitBriefPrint` renders title, appointment/date range, patient-reported label, editable text with preserved line breaks, and only explicitly selected images via existing signed view/lightbox behavior. Include a Print button calling `window.print()`.

- [ ] **Step 5: Verify**

```bash
cd frontend
npm test -- --run src/__tests__/components/VisitBriefBuilder.test.tsx src/__tests__/components/VisitBriefPrint.test.tsx src/__tests__/pages/HealthVisitBrief.test.tsx
npm run typecheck
```

- [ ] **Step 6: Run required lint gates and commit**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add frontend/src/hooks/useVisitBrief.ts frontend/src/pages/HealthVisitBrief.tsx frontend/src/components/VisitBriefBuilder.tsx frontend/src/components/VisitBriefPrint.tsx frontend/src/__tests__/components/VisitBriefBuilder.test.tsx frontend/src/__tests__/components/VisitBriefPrint.test.tsx frontend/src/__tests__/pages/HealthVisitBrief.test.tsx
git commit -m "feat: add printable visit briefs"
```

---

### Task 14: Shell Integration, Full Verification, and Authenticated Browser Walkthrough

**Files:**
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/AppShell.tsx`
- Modify: `frontend/src/components/TopNav.tsx`
- Modify: `frontend/src/index.css`
- Modify: `scripts/validate/flows.json`
- Test: `frontend/src/__tests__/App.test.tsx`
- Test: `frontend/src/__tests__/TopNav.test.tsx`

**Interfaces:**
- Merges reviewed Tasks 10–13 and resolves only integration conflicts.
- Adds `/health/visit-brief`.
- Maps `/fitness` to the existing `fitness` companion page ID and retains `/mental-health`.
- Adds print isolation for the visit brief.

- [ ] **Step 1: Merge reviewed frontend task commits**

Merge Task 10–13 one at a time. Ensure Task 9’s shared types/components remain the single implementation; do not copy them into page tasks.

- [ ] **Step 2: Add route, shell mapping, navigation copy, and print CSS**

Add the visit-brief route. Add missing `"/fitness": "fitness"` in `AppShell` to match `CompanionRail`. Rename the Track navigation label from “Fitness” to “Physical Health” while keeping `/fitness`.

Use `@media print` to hide app navigation, companion rail, builder controls, and buttons; remove card shadows/borders that waste page space; preserve readable black text and image page breaks.

- [ ] **Step 3: Add validation-flow mapping**

Add a `health` entry in `scripts/validate/flows.json` covering:

- Files under `backend/app/domains/health/` and the new frontend health files.
- Endpoints under `/api/health`.
- UI paths `/fitness`, `/mental-health`, `/journal`, and `/health/visit-brief`.
- API checks for direct capture, confirmation, merge/reverse, period correction, brief selection, and user scoping.
- UI checks for both histories, retry retention, period flow, and print layout.

- [ ] **Step 4: Run all automated verification**

```bash
cd backend
uv run alembic upgrade head
uv run alembic heads
uv run pytest
uv run ruff check .
uv run ruff format .

cd ../frontend
npm test -- --run
npm run typecheck
npm run lint
npm run build
```

Expected: one Alembic head; every command exits zero.

- [ ] **Step 5: Start the local app and authenticate**

Use the `local-browser-testing` skill. Start the app with the repo’s normal `make dev` flow. Open `/login` and sign in with credentials from `.env.test.local`.

- [ ] **Step 6: Verify every required browser flow**

At desktop and mobile widths:

1. `/fitness?tab=issues`: save a physical issue, retry a forced failed save without lost text, expand history, edit, attach/open an image.
2. `/mental-health?tab=issues`: save a mental issue and confirm no physical history leaks in.
3. `/journal`: extract a health observation, inspect missing-state labels, edit details, confirm, and verify exactly one occurrence.
4. Merge two same-domain issues, verify unique-day counts and both occurrences, then reverse.
5. Female profile: add, change, and remove a bleed day; verify history overlap changes without editing the occurrence.
6. Build separate physical and mental briefs; select excerpts/images explicitly; edit output; regenerate; open print preview.
7. Verify `/fitness?tab=fitness` and `/mental-health?tab=focus` still render their unchanged existing content.
8. Check browser console/network for errors and capture one desktop and one mobile screenshot per changed page.

- [ ] **Step 7: Run the spec coverage audit**

Map every item in the design’s Backend, Frontend, and Browser verification sections to a passing automated test or browser step above. Explicitly confirm every deferred item remains absent.

- [ ] **Step 8: Run required lint gates and commit integration**

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
git add frontend/src/App.tsx frontend/src/components/AppShell.tsx frontend/src/components/TopNav.tsx frontend/src/index.css scripts/validate/flows.json frontend/src/__tests__/App.test.tsx frontend/src/__tests__/TopNav.test.tsx
git commit -m "feat: integrate deep health tracker"
```

## Final Review Gate

Before merging the feature branch:

1. Confirm the migration has one head and no parallel task created another health migration.
2. Confirm no agent added a combined health page, new dependency, doctor record, crisis detector, diagnostic copy, image analysis, chart, or causal period wording.
3. Confirm every service query filters by `user_id` and every domain-sensitive operation filters by domain.
4. Confirm generic comment uploads and non-health suggestions retain their existing behavior.
5. Run a final whole-branch code review using `superpowers:requesting-code-review`.
6. Use `superpowers:finishing-a-development-branch` only after tests, linters, build, migration smoke, and browser verification pass.
