# Journal next-day planning

**Status:** Approved design

## Intent

Help the user turn stated next-day intent and deadline concern into a realistic Calendar proposal, while keeping all AI-derived task and schedule changes reviewable.

## Flow

1. At 23:00 local time, a scheduler extracts the day's non-empty Journal entry through the existing deduplicating pipeline, then upserts a `next_day_plan` notification keyed by user and tomorrow's date. If there is no entry, it still upserts the reminder.
2. Clicking the notification opens a planning-review modal. It contains only pending task-update and tomorrow-candidate suggestions sourced from that Journal entry. Other suggestion types remain in the bell.
3. Each card shows its source wording and an editable proposed task match, priority, due date, estimate, note, and `prefer_tomorrow` flag. Approve applies the selected update; dismiss applies nothing. Closing leaves all items and the notification unread.
4. When no planning suggestions remain pending, **Continue to tomorrow's calendar** navigates to `/planner?date=YYYY-MM-DD&from=journal`.
5. Calendar builds a proposal immediately. It includes normal `compute_day()` commitments, tasks, guidelines, and approved tomorrow preferences. When it detects a material tradeoff, it returns exactly one decision question to the existing Planner reasoning rail; submitting an answer immediately returns the editable proposal.
6. Proposal blocks retain existing per-block accept/reject controls. Accepted blocks are immutable to this flow. Later insights that would change one create a pending change suggestion instead.

## Data and APIs

- Reuse the existing `Suggestion` record and Journal-source deduplication. Add only `task_update` and `tomorrow_candidate` types with their target task and `prefer_tomorrow` fields in `parsed_data`; their existing pending/approved/dismissed lifecycle remains authoritative.
- Extend the extraction result with these suggestion types. Existing tasks are matched only when confident; otherwise the reviewer selects the target task. `tomorrow` sets `prefer_tomorrow`; explicit due-date language sets `due_date`.
- Add a planning-filtered view and structured edit payload to the existing suggestions API. Approval routes `task_update` through the existing task-update service; it does not create duplicate tasks.
- Add `GET /planner/next-day-context?source_id=` (or extend the existing plan request) to return unresolved review state and approved tomorrow preferences. Extend `POST /planner/ai-plan` to return either one `planning_question` or the current proposal. The follow-up answer resubmits the same tomorrow context.
- Broaden notification inbox/read queries beyond weekly reflection notifications so `next_day_plan` appears in the existing chronological bell. Upsert uses `ref_id=tomorrow date`.

## UI

- Reuse the warm modal pattern shown in [the approved mockup](../mockups/2026-08-02-journal-next-day-planning-mockup.html). It has no global chat input.
- The modal is launched from the bell and must restore focus to that control on close. On mobile it fills the available screen width.
- Reuse the Planner's existing Reasoning Rail for the one tradeoff card. Do not add a persistent chat surface to CompanionRail.
- Preserve Journal's **Extract insights** wording. After 23:00 it remains available; if the result changes planning context, upsert/reopen the one reminder.

## Non-goals

- No automatic task mutation, calendar-block mutation, general chat assistant, or user-configurable evening cutoff in V1.
- No plan persistence beyond existing accepted time blocks; an unaccepted proposal remains transient.
- No false deadline from “tomorrow,” and no extraction on each autosave or page load.

## Acceptance criteria

1. Exactly one local-23:00 `next_day_plan` reminder is created or refreshed per user/tomorrow, whether or not a Journal entry exists.
2. The review modal contains only planning suggestions for its Journal entry, supports edit/approve/dismiss, and resumes unchanged after close.
3. Task updates modify the confirmed existing task; ambiguous matches require reviewer selection; “tomorrow” remains a preference unless explicitly due.
4. Continuing opens tomorrow's Calendar and immediately produces either one material-tradeoff question or the editable proposal.
5. Accepted blocks are never overwritten; later conflicts are pending suggestions.
6. A late **Extract insights** run refreshes the one reminder only when planning context changed.
