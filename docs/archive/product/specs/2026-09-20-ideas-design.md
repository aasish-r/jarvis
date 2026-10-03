# Ideas — lists you can star, and Jarvis can recall

> Date: 2026-09-20
> Branch: `feature/idea-lists` (worktree `.worktrees/idea-lists`)
> Mockup: `docs/product/mockups/2026-09-20-ideas-mockup.html`
> Status: approved for build

## 1. Product intent

The user keeps their own idea lists — Date ideas, Wedding ideas, Shopping ideas,
Gift ideas — instead of losing them to Notes, chat scrollback, or the internet.
A list can be attached to a task (e.g. **Wedding ideas** ↔ **Wedding planning**)
so the ideas sit next to the work they belong to. An idea can be starred as one
the user actually liked.

The point of the feature is the recall: when the user says *"suggest a date
idea"*, Jarvis answers from the user's own starred ideas rather than a generic
model answer, and says so plainly when nothing has been saved yet.

### Non-goals (v1)

- Telegram capture, and any capture surface other than the web app + Assistant.
- Ratings beyond a single boolean favourite (no 1–5 stars).
- Tags, sharing, URL unfurling/auto-fetch, images.
- Ideas in more than one list; links to goals (tasks only).
- Surfacing ideas through ambient prompt injection (see §4.4).
- Idea lifecycle states (tried / bought / done) — future.

## 2. User flow

1. **Create a list** on `/ideas` (rail: `+ New list`). Name is the only required
   field.
2. **Add an idea** inside a list: title, optional note, optional link, optional
   favourite. The mockup's compact popover.
3. **Star** the ideas worth remembering; the list can be filtered to favourites.
4. **Link the list to a task** from the list header popover. Many lists per task,
   many tasks per list.
5. **Ask Jarvis**: *"suggest a date idea"* → `ideas.search` runs, results render
   in the Pane and the Assistant answers from the starred ones. Empty or no
   match → the Assistant says nothing of theirs matched, then offers generic
   suggestions clearly labelled as generic.
6. **Capture by chat**: *"remember this as a date idea: pottery class on Lavelle
   Road"* → `ideas.add`, auto-applied, undo offered.
7. **Link by chat**: *"link Date ideas to the wedding task"* → `ideas.link`.

## 3. Data model

New domain `backend/app/domains/ideas/`. All rows carry `user_id`; every read and
write is scoped by it.

### `idea_lists`

| Column | Type | Notes |
|---|---|---|
| `id` | String(36) PK | uuid4 |
| `user_id` | FK `users.id`, not null | |
| `name` | String(200), not null | unique per user, case-insensitive |
| `description` | Text, not null, default `""` | |
| `created_at` / `updated_at` | DateTime, `func.now()` | `updated_at` onupdate |

### `ideas`

| Column | Type | Notes |
|---|---|---|
| `id` | String(36) PK | uuid4 |
| `user_id` | FK `users.id`, not null | |
| `list_id` | FK `idea_lists.id`, not null, indexed | one list per idea (v1) |
| `title` | String(500), not null | |
| `note` | Text, not null, default `""` | |
| `url` | String(1000), nullable | |
| `is_favourite` | Boolean, not null, default `false` | the "I liked it" signal |
| `created_at` / `updated_at` | DateTime, `func.now()` | `updated_at` onupdate |

### `idea_list_tasks`

| Column | Type | Notes |
|---|---|---|
| `id` | String(36) PK | uuid4 |
| `user_id` | FK `users.id`, not null | |
| `list_id` | FK `idea_lists.id`, not null | |
| `task_id` | FK `tasks.id`, not null | |
| `created_at` | DateTime, `func.now()` | |

`UniqueConstraint("list_id", "task_id")`.

### Migration

One Alembic revision creating the three tables. Add
`import app.domains.ideas.models  # noqa: F401` to `backend/alembic/env.py`.

## 4. Backend

### 4.1 Service — `app/domains/ideas/service.py`

No domain logic in the router or capabilities. Scoped by `user_id` throughout.

```python
async def list_idea_lists(db, user_id) -> list[IdeaList]
async def get_idea_list(db, user_id, list_id) -> IdeaList | None
async def resolve_idea_list(db, user_id, ref) -> IdeaList | None      # id or case-insensitive name
async def get_or_create_idea_list(db, user_id, name) -> IdeaList
async def create_idea_list(db, user_id, name, description="") -> IdeaList
async def update_idea_list(db, list, data) -> IdeaList
async def delete_idea_list(db, list) -> None
async def list_ideas(db, user_id, list_id=None, favourites_only=False, query=None) -> list[Idea]
async def get_idea(db, user_id, idea_id) -> Idea | None
async def create_idea(db, user_id, data) -> Idea
async def update_idea(db, idea, data) -> Idea
async def delete_idea(db, idea) -> None
async def link_task(db, user_id, list, task_id) -> None                # idempotent
async def unlink_task(db, user_id, list, task_id) -> None
async def list_linked_tasks(db, user_id, list_id) -> list[Task]
```

- Writes call `emit_effect("ideas")` (`app.core.effects`), mirroring `goals`.
- `list_ideas` query matching: case-insensitive; an idea matches when the query is
  a substring of the **list name**, `title`, or `note`; otherwise when any query
  token is a substring. Ranked `is_favourite DESC, updated_at DESC`.
- `link_task` verifies the task belongs to the user; duplicate links are a no-op.
- `resolve_idea_list` is the seam used by chat (`ideas.add`, `ideas.link`) so the
  model can name a list instead of an id.

### 4.2 REST — `app/domains/ideas/router.py`, prefix `/api/ideas`

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/lists` | — | `IdeaListResponse[]` |
| POST | `/lists` | `{name, description?}` | `IdeaListResponse` |
| PATCH | `/lists/{list_id}` | `{name?, description?}` | `IdeaListResponse` |
| DELETE | `/lists/{list_id}` | — | 204 |
| POST | `/lists/{list_id}/tasks` | `{task_id}` | 204 |
| DELETE | `/lists/{list_id}/tasks/{task_id}` | — | 204 |
| GET | `` | `?list_id=&favourites_only=&q=` | `IdeaResponse[]` |
| POST | `` | `{list_id, title, note?, url?, is_favourite?}` | `IdeaResponse` |
| PATCH | `/{idea_id}` | `{list_id?, title?, note?, url?, is_favourite?}` | `IdeaResponse` |
| DELETE | `/{idea_id}` | — | 204 |

`IdeaListResponse`: `id, name, description, idea_count, linked_tasks:[{id,title}],
created_at, updated_at`.
`IdeaResponse`: `id, list_id, list_name, title, note, url, is_favourite,
created_at, updated_at`.

Errors: 404 when a list/idea is missing or owned by someone else; 400 on empty
`name`/`title` or an unknown `list_id`. Register the router in
`backend/app/main.py`.

### 4.3 Capabilities — `app/ai/capabilities/ideas.py`

Thin wrappers over the service (ADR-0003); register all of them in
`build_default_registry()`.

| Name | Scope | Input | Notes |
|---|---|---|---|
| `ideas.search` | read | `query?`, `list?`, `favourites_only=False` | Returns `ideas.list` View Ref; output also carries `lists` for the empty fallback |
| `ideas.lists` | read | — | All lists with counts + linked tasks |
| `ideas.add` | write | `list`, `title`, `note?`, `url?`, `favourite=False` | `get_or_create` the list by name; undo → `ideas.delete` |
| `ideas.create_list` | write | `name`, `description?` | undo → `ideas.delete_list` |
| `ideas.link` | write | `list`, `task_id` | Model resolves the task via `tasks.list` first; undo → `ideas.unlink` |
| `ideas.unlink` | write | `list`, `task_id` | |
| `ideas.delete` | destructive | `idea_id` | Also the undo target for `ideas.add` |
| `ideas.delete_list` | destructive | `list_id` | Also the undo target for `ideas.create_list` |

`ideas.search` output: `{query, list_name|null, matched: bool, total, lists:
[{id,name,count}], ideas: [{id,list_id,list_name,title,note,url,is_favourite}]}`.
`matched` is false when the resolved filters return nothing, so the Assistant can
say "nothing of yours matched" before falling back.

`ideas.search` returns `ViewReference(component_id="ideas.list", params={...same
payload...})`. Add an `ideas.list` spec to `VIEW_COMPONENTS`
(`app/ai/capabilities/views.py`), `form="both"`, no actions in v1.

### 4.4 Routing and prompting

- `NAMESPACE_ROUTING_KEYWORDS["ideas"] = {"idea","ideas","suggest","suggestion",
  "suggestions","recommend","recommendation","recommendations","inspiration",
  "wishlist","gift","gifts"}`. No ambient injection: discovery works because
  `ideas.search` matches list names as well as idea text.
- Add one static instruction to `ASSISTANT_SYSTEM_PROMPT` in `app/ai/assistant.py`:
  when the user asks to suggest/recommend/come up with an idea, call
  `ideas__search` first, prefer their starred ideas, and only fall back to general
  suggestions when the search returns nothing — saying plainly that nothing was
  saved. No user data enters the prompt.

## 5. Frontend

| File | Purpose |
|---|---|
| `types/ideas.ts` | `IdeaList`, `Idea`, create/update payloads |
| `api/ideas.ts` | typed wrappers over `/api/ideas` via `api/client` |
| `hooks/useIdeas.ts` | react-query loaders/mutations for lists + ideas |
| `pages/Ideas.tsx` | the Workspace: list rail + ideas column + editor/link popovers |
| `viewComponents/IdeaListView.tsx` | renders the `ideas.list` View Ref in the Pane |
| `viewComponents/index.ts` | register `ideas.list` |
| `App.tsx` | `/ideas` route inside `AppShell` |
| `components/TopNav.tsx` | add Ideas to the Planner verb (and mobile menu) |
| `types/api.ts` + `lib/pages.ts` + `components/CompanionRail.tsx` | add `ideas` page id (empty widgets) |
| `lib/effects.ts` | `ideas: () => [["ideas"], ["ideaLists"]]` |

UI is built from `frontend/src/ui` primitives only; no raw palette/hex/arbitrary
type. Favourite is a gold star; absences are quiet (`EmptyState`), never amber or
red.

## 6. Validation and error handling

- List/idea names and titles are trimmed; empty after trim → 400.
- Duplicate list name per user → 400 with a friendly message (case-insensitive).
- Unknown `list_id`/`task_id` → 404; cross-user ids are 404, never 403.
- `ideas.add` to a name that doesn't exist creates the list (friction-free
  capture); `ideas.link` to an unknown list returns a normal tool error the model
  relays, never a silent success.
- `ideas.search` with no query and no list returns every idea, ranked favourites
  first, plus the list index.

## 7. Acceptance criteria

1. `/ideas` lists all lists with counts and linked-task chips; create/rename/
   delete list; create/edit/delete idea; toggle favourite; filter favourites;
   link/unlink a task — all from the page.
2. All API reads/writes are `user_id`-scoped; a second user's list/idea is a 404.
3. Chat "remember this as a date idea: …" calls `ideas.add`, the idea appears,
   and undo removes it.
4. Chat "suggest a date idea" with a populated, starred list returns the starred
   ideas and renders the `ideas.list` Pane; the reply names the list.
5. Chat "suggest a gift idea" with no Gift list returns `matched: false` and the
   Assistant says nothing was saved before offering generic suggestions.
6. "link Date ideas to the wedding task" calls `ideas.link` and the chip appears
   on the list.
7. Backend tests, frontend tests, `ruff`, and `npm run lint` all pass; browser
   check covers `/ideas` plus an adjacent route, empty and populated states.

## 8. Key decisions

| Decision | Rationale |
|---|---|
| New `ideas` domain, not a goal/task variant | An idea is a candidate, not a commitment (goal) or an action (task); overloading either muddies their lifecycles. |
| List → Ideas, one list per idea (v1) | Matches how people actually keep lists; multi-list membership adds a junction with no demonstrated need. |
| Lists link to tasks (not goals) via junction | The user's example is list ↔ task; many-to-many is the honest shape for it. |
| Boolean favourite, not a rating | "Ideas I found good" is a keep/toss signal; a scale invites deciding when not to. |
| Tool call, not ambient prompt injection | Keeps user data out of every turn and gives one testable, scoped retrieval path; search matching list names supplies the discovery ambient awareness would have. |
| Deterministic substring search, no embeddings | Single-user scale; predictable, testable, and explainable. Embeddings can come later behind the same capability. |
