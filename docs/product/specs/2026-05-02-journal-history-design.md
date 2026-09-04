# Journal History — Date Strip + Future Search Vision

> Date: 2026-05-02
> Scope: Phase 2 — date navigator strip on Journal page. Phase 4 — conversational rail search.
> Companion spec: [UI Design System](2026-04-29-ui-design-system.md) §7 (Journal page)
> Brainstorm mockups: `.superpowers/brainstorm/43303-1777699949/content/`

## 1. Design Decisions

| # | Decision | Reasoning |
|---|---|---|
| 1 | Date strip above editor, not left pane sidebar | Left pane squeezes the writing area and adds a 3rd column. Date strip is minimal — preserves the clean, focused writing surface. |
| 2 | Filled dots for days with entries | Calendar-like mental model. Users can see journaling consistency at a glance without text previews. |
| 3 | Past entries are read-only in the main editor | Journal is one-entry-per-day, autosaved. Editing past entries creates confusion about extraction state. Read-only with a "read-only" chip is clear. |
| 4 | No tabs — date strip + rail search results serve as navigation | Tabs add permanent chrome (34px tab bar) to a deliberately bare page. The date strip already navigates; rail search results (Phase 4) function as tabs. Avoids VS Code / browser aesthetic that conflicts with Jarvis's warm, reflective personality. |
| 5 | Clicking a selected search result deselects and returns to today | Natural toggle — click to open, click again to dismiss. Avoids needing a separate "back to today" affordance in most cases. "← Back to today" link kept as fallback when context is scrolled away. |
| 6 | Conversational rail search deferred to Phase 4 | Search is the primary use case for history, but requires LLM integration (semantic matching, synthesis). Phase 2 ships the date strip for basic browsing. Phase 4 adds the full conversational search when Chat infrastructure exists. |
| 7 | Search backend: keyword in Phase 4 MVP, embeddings later | Matches the `related_entry` widget phasing. Keyword/FTS5 first, embeddings when available. Synthesis blurb requires a small LLM call on matched results. |

## 2. Phase 2 Scope: Date Navigator Strip

### 2.1 Layout

```
┌────────────────────────────────────────────────┬──────────┐
│ Top nav                                        │          │
├────────────────────────────────────────────────┤   Rail   │
│                                                │          │
│  ← [28] [29●] [30●] [1] [2■] →    🔍 Search  │          │
│                                                │          │
│  FRIDAY · MAY 2                                │          │
│                                                │          │
│  How was today?                                │          │
│                                                │          │
│  [  writing area                              ]│          │
│                                                │          │
│  ──────────────────────────────────            │          │
│  Autosaving              [ Save & extract ]    │          │
│                                                │          │
└────────────────────────────────────────────────┴──────────┘
```

### 2.2 Date strip component

| Element | Details |
|---|---|
| Container | Horizontal row, vertically centered, between top nav and date eyebrow label |
| Date bubbles | 32×32px circles, 4px gap between them. Show 5–7 days at a time (current week centered on today). |
| Today | Filled dark (`bg.button.primary` / `#2d2a26`), white text, weight 600 |
| Day with entry | Filled soft (`accent.gold.pale` / `#ece0cc`), `text.dim` text |
| Day without entry | Transparent, `text.dim` text |
| Selected past day | Filled gold (`accent.gold` / `#c89b63`), white text, weight 600 |
| Arrow buttons | `←` / `→` at edges, `text.dim`, shift the visible window by 7 days |
| Search affordance | Right-aligned, gold text + magnifying glass icon. Phase 2: hidden (not rendered). Phase 4: visible, opens rail search. |

### 2.3 Interaction behavior

| Action | Result |
|---|---|
| Click a past date with entry | Date strip highlights it gold. Main editor loads that day's entry read-only. Date eyebrow updates. Footer shows word count + extraction status (no Save & extract button). |
| Click a past date without entry | No action (dot is not clickable / cursor: default). |
| Click today's dot | Returns to today's entry in edit mode. Normal footer with Save & extract. |
| Click the already-selected past date | Deselects it, returns to today (toggle behavior). |
| Arrow left/right | Shifts visible date window by 7 days. Animates with 160ms ease-out slide. |
| Keyboard: left/right arrow (when strip focused) | Moves selection to adjacent day. |

### 2.4 Read-only state

When viewing a past entry:

- Textarea replaced with a `<div>` (same Fraunces typography, same line-height).
- A "read-only" pill chip appears next to the date heading: `bg.chip`, `text.muted`, `radius.pill`.
- Footer: left shows `"April 18, 2026 · 89 words"`, right shows `"extracted · 4 items"` (or `"not extracted"` if the user never clicked extract).
- "Save & extract" button hidden.
- "← Back to today" link appears right-aligned in the date strip area, gold text, `accent.gold`.

### 2.5 Typography and tokens

All tokens from the existing design system (§2 of `2026-04-29-ui-design-system.md`). No new tokens needed.

| Element | Token |
|---|---|
| Date numbers in bubbles | Inter 11px, weight 400 |
| Today bubble number | Inter 11px, weight 600 |
| Arrow buttons | 16px, `text.dim` |
| "Search" label | Inter 11px, `accent.gold` |
| "read-only" chip | Inter 10px, `text.muted`, bg `bg.chip`, padding 2px 8px |
| "← Back to today" | Inter 11px, `accent.gold`, weight 500 |

### 2.6 Mobile (< 768px)

- Date strip becomes a horizontally scrollable row with momentum scrolling.
- Arrow buttons hidden (swipe replaces them).
- Search affordance hidden (Phase 2 doesn't implement it anyway).
- Bubbles shrink to 28×28px, gap to 3px.

## 3. API Changes

### 3.1 Existing endpoints (sufficient for Phase 2)

| Endpoint | Use |
|---|---|
| `GET /api/journal/{date}` | Load a specific day's entry when user clicks a date bubble |
| `GET /api/journal/recent?days=N` | Populate the date strip — need to know which dates have entries |

### 3.2 New endpoint needed

**`GET /api/journal/dates?from=YYYY-MM-DD&to=YYYY-MM-DD`** — Returns an array of dates that have journal entries in the given range. Lightweight — no content, just dates. Used to render filled vs empty dots as the user scrolls weeks.

```json
// GET /api/journal/dates?from=2026-04-01&to=2026-05-02
{
  "dates": ["2026-04-02", "2026-04-05", "2026-04-06", "2026-04-09", ...]
}
```

This avoids loading full entry content just to know which dots to fill.

### 3.3 Backend service addition

```python
# journal/service.py — new function
async def list_entry_dates(
    db: AsyncSession, user_id: str, from_date: date, to_date: date
) -> list[date]:
    """Return dates that have journal entries in the given range."""
```

### 3.4 Schema addition

```python
# journal/schemas.py
class JournalDatesResponse(BaseModel):
    dates: list[date]
```

## 4. Frontend Components

### 4.1 New components

| Component | Location | Purpose |
|---|---|---|
| `DateStrip` | `src/components/DateStrip.tsx` | The date navigator strip. Receives `entryDates: Set<string>`, `selectedDate: string`, `onSelect: (date: string) => void`. |

### 4.2 Modified components

| Component | Change |
|---|---|
| `Journal.tsx` | Add `DateStrip` above the date eyebrow. Manage selected date state. When a past date is selected, fetch that entry and render read-only. |
| `useJournal.ts` | Accept an optional `date` parameter. When date !== today, return entry as read-only (no autosave, no extract). |

### 4.3 New hook

| Hook | Purpose |
|---|---|
| `useEntryDates(from, to)` | Fetches `GET /api/journal/dates?from=...&to=...`. Returns `Set<string>` of dates with entries. Refetches when window shifts. |

### 4.4 New API function

```typescript
// api/journal.ts
export async function listEntryDates(from: string, to: string): Promise<string[]>
```

## 5. Phase 4 Vision: Conversational Rail Search

This section documents the search design we brainstormed so it can be picked up without re-discovery.

### 5.1 Concept

Clicking "Search" on the date strip flips the companion rail from widgets into a conversational search mode. The user types a natural language query. Jarvis responds in the rail with matching entry cards (date + highlighted snippet) plus a brief AI synthesis. The main editor stays untouched — you can search while looking at today's entry.

### 5.2 Rail search UX

```
┌──────────────────────────────┐
│  ASK JARVIS              × close │
├──────────────────────────────┤
│                              │
│        ┌─────────────────┐   │
│        │ when did I feel │   │
│        │ burnt out?      │   │
│        └─────────────────┘   │
│                              │
│  I found 3 entries:          │
│                              │
│  ┌────────────────────────┐  │
│  │ APR 18 · viewing       │  │
│  │ "Completely burnt out  │  │
│  │  by evening..."        │  │
│  └────────────────────────┘  │
│  ┌────────────────────────┐  │
│  │ APR 9                  │  │
│  │ "Energy completely     │  │
│  │  gone by 3pm..."       │  │
│  └────────────────────────┘  │
│  ┌────────────────────────┐  │
│  │ MAR 27                 │  │
│  │ "That depleted feeling │  │
│  │  again..."             │  │
│  └────────────────────────┘  │
│                              │
│  ─────────────────────────   │
│  These tend to follow        │
│  stretches of short sleep    │
│  and high meeting load.      │
│                              │
├──────────────────────────────┤
│  Ask about your entries...   │
└──────────────────────────────┘
```

### 5.3 Interaction details

- **Trigger:** Click "Search" on date strip → rail widgets replaced by search conversation.
- **User query:** Dark bubble (right-aligned), same as chat message styling.
- **Jarvis response:** Fraunces italic intro + result cards + synthesis paragraph.
- **Result cards:** White bg, `border.default`. Clicking loads that day in the main editor (read-only). The card gains a 2px `accent.gold` border and shows "viewing" label.
- **Toggle behavior:** Clicking an already-selected (viewing) result card deselects it and returns to today's entry. Natural toggle — no separate "back" action needed in most cases.
- **"← Back to today" link:** Shown in date strip area as fallback when user has scrolled away from search context.
- **Close search:** "× close" in rail header. Rail returns to normal widgets. Editor returns to today.
- **Follow-up queries:** Text input at bottom of rail allows conversational follow-ups.

### 5.4 Rail = Jarvis's voice

The rail is already where Jarvis speaks (widgets are observations Jarvis volunteers). Search is Jarvis answering a direct question — same surface, different mode. This is a natural stepping stone to the Phase 4 Chat page: same conversational UX pattern in miniature.

### 5.5 Search backend (Phase 4)

| Phase | Approach |
|---|---|
| Phase 4 MVP | SQLite FTS5 full-text search + small LLM call for synthesis blurb. Query expansion (synonyms: "burnt out" → also "drained", "exhausted") via a lightweight LLM call. Default range: 1 month. |
| Phase 4+ | Embedding-based semantic search. Query "when was I happiest" matches entries about joy without literal keyword match. Same UX, better matching. |

### 5.6 API endpoints (Phase 4)

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/journal/search` | NL search — `{query: str, from_date?, to_date?}`. Returns `{results: [{date, snippet, score}], synthesis: str}` |

### 5.7 Mockup files

All brainstorm mockups preserved in `.superpowers/brainstorm/43303-1777699949/content/`:

- `journal-history-approaches.html` — 3 approach comparison (left pane, date strip, separate page)
- `rail-search-mockup.html` — side-by-side normal vs search-active rail
- `entry-navigation-tabs-vs-stack.html` — tabs vs rail-as-navigator comparison

## 6. Out of Scope

- Natural language search (Phase 4)
- Conversational rail search mode (Phase 4)
- Entry editing for past dates
- Search result highlighting in the editor
- Embedding-based semantic search (Phase 4+)
