# Bell Card Expand — Design

## Problem

Items in the notification bar (`BellDropdown`) show only the body text. Parsed details already returned by the API (priority, estimate, effort, due/scheduled dates, AI reasoning, linked goal) are invisible, so users can't judge what they're about to approve without clicking through to somewhere else.

## Non-goals

- Do not open `TaskDetailModal`. Suggestions are pre-approval `Suggestion` records, not `Task` rows; they have no status transitions or event history. Reusing that modal would either lie or require approve-on-click, which we explicitly want to avoid.
- No new API calls. `parsed_data` already rides along on the suggestion list.

## Design

Click the metadata row (or the chevron at its right edge) to expand the card in place and reveal parsed details. Clicking again collapses it. Only one card is expanded at a time across the dropdown.

### Interaction

- **Click target:** the metadata row (type chip + timestamp) and a new chevron affordance (`▸` collapsed, `▾` expanded) on the right edge of that row.
- **Body text** continues to be inline-editable via `InlineEdit` — its click handler is unaffected.
- **Approve / Dismiss** buttons are unaffected. They stop propagation naturally.
- **Expanded state is lifted to `BellDropdown`** as `expandedId: string | null`. Only one card expanded at a time keeps the dropdown height manageable.
- Collapsing behavior: opening a new card collapses the previous; closing the dropdown resets `expandedId`.

### Rendered details

Content is driven by `suggestion.type`. Task-type suggestions are the most common and get a familiar 2-column grid styled to match `TaskDetailModal`:

- Priority (`P{n}`)
- Estimate (`~{n}m` or `—`)
- Effort (`{level} · {category}` or `—`)
- Due date
- Scheduled (date + time if present)
- Linked goal (if `goal_name`)
- AI reasoning (full-width, italic)

Other types (fitness, nutrition, sleep, mental, event) render a generic key/value list from `parsed_data` with human-readable labels for known keys (see `backend/app/domains/suggestions/service.py` `_materialize_*` functions for the keys per type), falling back to the raw key for anything unknown.

Missing fields render as `—`.

### Components

One new small subcomponent `SuggestionDetails`, colocated in `BellCard.tsx`:

```
SuggestionDetails({ type, parsedData, goalName })
```

It encapsulates the type-dispatch and presentation so `BellCard` stays readable.

`BellCard` gains:
- `expanded: boolean` prop
- `onToggleExpand: () => void` prop
- A chevron rendered in the existing metadata row
- A click handler on the metadata row that calls `onToggleExpand`

`BellDropdown` gains:
- `expandedId: string | null` state
- Passes `expanded={expandedId === s.id}` and `onToggleExpand={() => setExpandedId(prev => prev === s.id ? null : s.id)}`
- Resets `expandedId` to `null` when the dropdown closes

### Accessibility

- Metadata row becomes a `<button>` (or `role="button"` with `tabIndex={0}`) with `aria-expanded={expanded}` and `aria-controls` pointing to the details block's `id`.
- Details block has a stable `id={"bell-details-" + suggestion.id}`.
- Keyboard: Enter/Space on the metadata row toggles expansion. The existing card-level Enter/Escape (approve/dismiss) still works when the details toggle isn't focused.

### Edge cases

- Empty `parsed_data` for a task: grid still renders with all `—`, ai_reasoning hidden.
- Unknown suggestion type: generic key/value list from `parsed_data`, no crash.
- Long `ai_reasoning`: wraps normally; dropdown already scrolls (max-h-[560px]).

## Testing

Vitest + React Testing Library in `frontend/src/__tests__/`:

- Task suggestion: click metadata row → details appear with priority/estimate/effort/dates/reasoning. Click again → collapsed.
- Expanding one card collapses another.
- Clicking Approve/Dismiss does not toggle expansion.
- Clicking the inline-edit body does not toggle expansion.
- Dropdown close resets `expandedId`.

## Files touched

- `frontend/src/components/BellCard.tsx` — add expanded/toggle props, chevron, details region, `SuggestionDetails` subcomponent.
- `frontend/src/components/BellDropdown.tsx` — lift `expandedId` state, wire props, reset on close.
- `frontend/src/__tests__/BellCard.test.tsx` (new) — tests above.
