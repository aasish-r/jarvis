> **Historical (2026-04-29).** Superseded by `frontend/src/ui/README.md` and `frontend/src/index.css`, which are the live source of truth.

# Jarvis UI Design System

> Date: 2026-04-29
> Scope: Design system + Phase 2 high-fidelity + Phase 3/4 directional sketches
> Companion artboards: https://app.paper.design/file/01KQC2XTYGKEGST8HY75MCM1NP (15 artboards, 00–14)

## Purpose

Replace the ad-hoc UI built in Phase 1 with an intentional design system that holds across all four phases. This spec is the source of truth for visual language, layout primitives, and interaction patterns. Phase 2 implementation must land against these tokens and components, not the current placeholder styles.

## 1. Product Principles

Three principles outrank everything else in this document. If a later design decision conflicts with one of these, the principle wins.

### 1.1 Witness, don't measure

Jarvis catches the user at the end of a long day. It does not grade them.

- Show effort and recent history, not distance from an ideal. Goals on Today read "worked on this 3 days this week", not "68% complete".
- Absences are gentle. Missing data renders as `—` or a quiet line, never amber or red. Do not use "not yet" warnings on landing surfaces.
- Affirm before prompting. A narration line comes before an ask.
- Questions, not instructions. "What are you carrying from today?" beats "Log your mood now."
- No streaks on Today. Streaks punish missed days. Progress page may show forgiving consistency, Today does not.

### 1.2 Companion rail as product primitive

The right rail is not a feature of the Journal page. It is a surface present on every primary page. It is how Jarvis proves it has been listening. When designing any new feature, first ask: *what is the widget version of this?* Widgets are the AI's stage — the page form is secondary.

### 1.3 Push-level adaptation (Phase 4)

Every copy-generating surface flexes to the user-configured push level (1–5). Witness framing is the Level 1 baseline. Higher levels **layer on** rigor; they do not replace warmth.

> Push level changes how hard Jarvis leans in. It never changes whose side Jarvis is on. Every prompt, even at Level 5, is in service of what the user said they wanted — drawn from their own past commitments. Never moralizing, never catastrophizing, never generic productivity-coach guilt.

Non-goals: push level does not change visuals, does not add urgency colors, does not add notifications, does not moralize.

Implementation: every AI copy call includes `push_level` + the user's stated plans from past entries. Every rail widget and Today narration template in this spec ships with a Level 1 / Level 5 pair so we know what adaptation looks like.

## 2. Design Tokens

### 2.1 Color

| Token | Hex | Use |
|---|---|---|
| `bg.page` | `#faf7f2` | Page background (warm off-white) |
| `bg.rail` | `#f6f2ea` | Companion rail background (slightly cooler) |
| `bg.card` | `#ffffff` | Cards, inputs, elevated surfaces |
| `bg.chip` | `#f0ebe2` | Tag chips, muted pills |
| `border.default` | `#e4ddd1` | Card borders, dividers |
| `border.subtle` | `#f0ebe2` | Header/rail dividers |
| `border.focus` | `#c89b63` | Active field, editing state |
| `text.primary` | `#2d2a26` | Body text, headings |
| `text.secondary` | `#4a453d` | Body prose, quotes |
| `text.muted` | `#6b655c` | Nav, secondary labels |
| `text.dim` | `#8a8379` | Timestamps, placeholders, microcopy |
| `text.disabled` | `#c4beb4` | Drag handles, dormant icons |
| `accent.gold` | `#c89b63` | Primary accent (progress, links, edit affordance) |
| `accent.gold.soft` | `#d9b889` | Softer accent |
| `accent.gold.pale` | `#ece0cc` | Bar backgrounds |
| `accent.red` | `#c25a3e` | High-priority left bar, destructive action |
| `text.oncard.dark` | `#faf7f2` | Text on dark buttons |
| `bg.button.primary` | `#2d2a26` | Primary button background |

No blues, no purples, no cool grays. No green for "success" (witness framing — nothing needs celebrating). No amber warnings (absences are gentle).

### 2.2 Typography

| Token | Family | Use |
|---|---|---|
| `font.serif` | Fraunces (variable) | Headings, affirmations, reflective prompts, rail prose |
| `font.sans` | Inter | UI text, labels, buttons, metadata |
| `font.mono` | JetBrains Mono | Numeric data *only if* needed (sparingly) |

Type scale (baseline 14px body):

| Token | Size / LH / Weight / Tracking | Use |
|---|---|---|
| `heading.display` | 32 / 1.15 / 400 / -0.02em | Page hero ("Good evening, Aasish") |
| `heading.section` | 22–26 / 1.2 / 400 / -0.015em | Journal prompt, section titles |
| `heading.rail` | 14 / 1.3 / 500 / -0.01em | Rail edit mode "Your widgets" |
| `body.serif` | 14–15 / 1.7 / 400 | Narration prose, affirmations |
| `body.serif.quote` | 11–13 / 1.55 / italic | Rail quotes from past entries |
| `body.sans` | 12–13 / 1.5 / 400 | Card text, task bodies |
| `label.small` | 11 / 1.4 / 400 | Secondary UI labels |
| `label.micro` | 9–10 / uppercase / 0.1em tracking | Section labels, timestamps |
| `button` | 12 / 500 | Buttons |

Fraunces is used for anything emotionally weighted. Inter for anything operational. The boundary is intentional — mixing them up erodes the calm feel.

### 2.3 Spacing

Base unit: 4px. Used sizes: 4, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32, 40, 48, 56, 64, 72.

- Main column padding: 48–72px horizontal, 40–56px vertical — generous.
- Rail padding: 24–28px.
- Card padding: 12–16px.
- Gap between stacked rail widgets: 18–22px.

### 2.4 Radius

| Token | px | Use |
|---|---|---|
| `radius.sm` | 4 | Inline edit input |
| `radius.md` | 5–6 | Buttons, bell cards, small cards |
| `radius.lg` | 8 | Main containers, rail edit panel |
| `radius.pill` | 14 | Chips |

### 2.5 Elevation

No drop shadows by default. Separation comes from color (rail vs page vs card) and 1px borders. A single soft shadow is reserved for the bell dropdown to float above content.

- `shadow.floating`: `0 6px 20px rgba(45, 42, 38, 0.08)` — bell dropdown only.

### 2.6 Motion

- Inline edit field transition: 120ms ease-out (border color).
- Rail widget reorder: 160ms ease-out.
- Dropdown open: 120ms ease-out + fade from 0.92 → 1.
- No bounces, no springs, no micro-interactions on hover that imply gamification.

## 3. Layout Shell

### 3.1 Global structure

```
┌─────────────────────────────────────────────────────┐
│  Top nav (56px)                                     │
├─────────────────────────────────────────────┬───────┤
│                                             │       │
│  Main column                                │  Rail │
│  (centered, max-width 620–640px)            │ 260px │
│                                             │       │
└─────────────────────────────────────────────┴───────┘
```

- Top nav: 56px tall, horizontal padding 32px.
- Main column: centered, `max-width: 640px`, padding 48–72px horizontal, 40–56px vertical.
- Rail: fixed 260px wide, left border 1px, background `bg.rail`.
- Page background: `bg.page`.

Collapsed rail (⌘\): rail collapses to a thin 16px tab with a chevron. Main column remains centered; it does not expand to fill the space. Per-page state persisted.

### 3.2 Top nav

| Element | Details |
|---|---|
| Logo | Fraunces "Jarvis", 14–16px, weight 500 |
| Verb nav | Inter 12px muted: `Today` · `Reflect ▾` · `Track ▾` · `Plan ▾` |
| Active verb | text.primary + 1px solid underline beneath (2px padding-bottom) |
| Bell | top-right, icon + 14px red dot with count when >0 |
| User menu | "Aasish ▾", 11px muted |

Dropdown menus on verbs open on hover and tap. Clicking the verb label itself (without opening the dropdown) goes to the verb's default destination:

- Reflect → Journal
- Track → Goals
- Plan → Planner (Phase 3+) or Tasks (Phase 3+)

### 3.3 Information architecture

| Verb | Phase 2 | Phase 3 | Phase 4 |
|---|---|---|---|
| Today | Dashboard (witness framing) | + daily plan preview | + morning chat |
| Reflect | Journal (default), Weekly summary | — | + Chat, + Voice capture |
| Track | Goals (default), Progress | + Tasks | + Fitness coach, + Mental coach, + custom domains |
| Plan | — | Planner (default), Tasks | + Integrations (Google Cal), + Telegram bindings |

No standalone "Review" page. Pending AI suggestions live in the bell (see §5).

### 3.4 Mobile

Breakpoint: `<768px`.

- Top nav collapses. Logo stays. Verbs become a single hamburger menu.
- Main column becomes full-width with 24px padding.
- Rail moves below main content as a collapsible panel. Header reads "Jarvis notices — tap to expand". Same widgets, vertical stack.
- Bell stays top-right.

## 4. Companion Rail

The rail is a product-level primitive. §1.2 covers the principle; this section covers implementation.

### 4.1 Data model

```ts
type Widget = {
  id: string                    // "yesterday", "open_loops", "body_today"
  name: string                  // "Yesterday"
  description: string           // for the widget picker
  compatiblePages: PageId[]     // ["today", "journal", "progress"]
  defaultPriority: number       // used when auto-selecting per page
  introducedInPhase: 2 | 3 | 4
  render: (ctx: WidgetContext) => ReactNode
}

type PageMeta = {
  id: PageId                    // "today", "journal", "goals"
  supportedWidgets: WidgetId[]  // widgets this page CAN display (catalog filter)
  defaultRailWidgets: WidgetId[]// initial set shown to a new user before they customize
}

// Rules:
// - defaultRailWidgets seeds a new user's enabledWidgets list on first visit.
// - After initial seeding, user.enabledWidgets is authoritative; defaults are
//   NOT re-applied (no auto-reset when new widgets ship).
// - When a new widget is introduced (new phase), it starts disabled for
//   existing users. It appears in "Available" on pages where it's compatible.

type UserConfig = {
  enabledWidgets: WidgetId[]    // ordered list — user's global preference
  pageOverrides?: {             // Phase 3+: pin/hide per page
    [page: PageId]: {
      pinned?: WidgetId[]
      hidden?: WidgetId[]
    }
  }
  railCollapsedByPage: { [page: PageId]: boolean }
  pushLevel: 1 | 2 | 3 | 4 | 5  // §1.3
}

// Per-page rail content =
//   intersection(user.enabledWidgets, page.supportedWidgets)
//   - pageOverrides.hidden
//   + pageOverrides.pinned
//   capped to ~3–5 items by Jarvis' relevance ranking
```

### 4.2 Widget catalog (Phase 2 launch set)

| Widget | Purpose | Compatible pages |
|---|---|---|
| `yesterday` | Excerpt from yesterday's journal | today, journal |
| `open_loops` | Tasks mentioned in past entries, not yet done | today, journal, goals |
| `patterns` | 1–3 AI observations, generated weekly | journal, progress |
| `body_today` | Sleep · move · water · food logged today | today, journal, progress |
| `open_goals` | In-motion goals with tiny progress bars | today, goals, progress |
| `momentum` | Goal-specific velocity | goals, progress |
| `streak` | Consistency stat, forgiving format | progress (not today — §1.1) |
| `week_question` | Reflective prompt, rotates Sunday | today, journal |
| `related_entry` | Semantically similar past entry | journal |
| `jarvis_memory` | Long-term user-taught facts | today, journal, goals |

### 4.3 Widget catalog (later phases — directional)

Phase 3: `tomorrow_calendar`, `daily_plan_preview`, `task_backlog_peek`, `recent_captures` (surfaces last 3 Telegram captures today).
Phase 4: `quick_capture_chat`, `coach_nudge`, `voice_input`.

### 4.4 Resting state

```
┌──────────────────────────────┐
│                              │
│  LABEL                       │
│  content                     │
│                              │
│  LABEL                       │
│  content                     │
│                              │
│  LABEL                       │
│  content                     │
│                              │
│  LABEL                       │
│  content                     │
│                              │
│  ─────────────────────────   │
│  ⚙ Manage widgets            │
└──────────────────────────────┘
```

- Each section: label (`label.micro`, 8–10px) + body (11–14px depending on widget).
- Gap between sections: 18–22px.
- "Manage widgets" pinned at the bottom — always visible, never scrolls away.

### 4.5 Edit mode (inline)

Click "Manage widgets" → rail flips in place. Main content is unchanged. No modal, no page change.

```
┌──────────────────────────────┐
│  Your widgets           Done │
│                              │
│  ⋮⋮ Yesterday            −   │
│  ⋮⋮ Open loops           −   │
│  ⋮⋮ Patterns             −   │
│  ⋮⋮ This week's question −   │
│                              │
│  ─────────────────────────   │
│  AVAILABLE                   │
│                              │
│  + Body today                │
│  + Open goals                │
│  + Momentum                  │
│  + Streak                    │
│  + Related past entry        │
│  + From Jarvis' memory       │
└──────────────────────────────┘
```

- "Your widgets" = user's enabled widgets, filtered to those compatible with current page, in user's chosen order.
- "Available" = `page.supportedWidgets ∩ catalog − user.enabledWidgets`, sorted by `defaultPriority`.
- Drag `⋮⋮` to reorder. Changes save on release.
- Tap `−` to remove from enabled list. Tap `+` to add (appears at the end).
- "Done" returns rail to resting state. No explicit save — everything is live.

### 4.6 Tone rules

- Widget copy is **calm by default**. A "Patterns" widget may say "3rd late night this week" but never "You're ruining your sleep."
- Observations use **"I notice"** or narrated-fact language, never second-person accusations.
- Widgets do not live-update while a user reads or writes. Refresh on page load or explicit user save.
- When push level rises (§1.3), widget copy adds references to the user's own stated plans, never external standards.

Example — `patterns` widget at Level 1 vs Level 5:

| Level | Copy |
|---|---|
| 1 | "3rd late night this week." |
| 3 | "3rd late night this week. Sleep trending toward 6h." |
| 5 | "3rd late night this week. You told yourself on Sunday you'd be in bed by 11." |

## 5. Bell — AI Suggestions

### 5.1 Trigger and count

- Icon: `🔔` (or Lucide `bell` icon) in top-right, 14–16px.
- Count badge: 14px red circle with white numeral, positioned top-right of icon, visible when `pending > 0`.
- Click → dropdown opens below the icon, 380px wide, floating with `shadow.floating`.

### 5.2 Dropdown (≤8 items)

```
┌────────────────────────────────────────────┐
│ Pending suggestions              3         │
├────────────────────────────────────────────┤
│                                            │
│  TASK  · from journal · 2m ago             │
│  Call amma at 9pm                          │
│  [ ✓ Approve ] [ ✕ ]                       │
│                                            │
├────────────────────────────────────────────┤
│  TASK  HIGH PRIORITY · 5m ago              │
│  Pay rent before Friday              (red) │
│  [ ✓ Approve ] [ ✕ ]                       │
│                                            │
├────────────────────────────────────────────┤
│  TASK · 8m ago                             │
│  Draft the retro doc for Tuesday sync      │
│  ↳ linked to Ship Jarvis MVP               │
│  [ ✓ Approve ] [ ✕ ]                       │
│                                            │
└────────────────────────────────────────────┘
```

### 5.3 Drawer escape hatch (>8 items)

When `pending > 8`: dropdown shows top 8 by recency + a footer "View all (23)" → opens a 480px right-anchored drawer with all pending items, same card pattern, full-height.

### 5.4 Card anatomy

Each card is minimal. Text is the task.

| Element | Rule |
|---|---|
| Type label + metadata | `label.micro` row: TYPE · source · timestamp |
| Body text | `body.sans`, 14px, clickable → inline edit |
| Priority | Hidden for levels 1–3. Shown as "HIGH PRIORITY" label in `accent.red` + left border `3px solid accent.red` for levels 4–5. Clicking the label opens a 1–5 dropdown (lets user lower). To **raise** priority from hidden state: right-click (or long-press) on the card body → context menu with "Raise priority". Also editable after approval on the Tasks page (Phase 3). |
| Goal link | Shown only if AI linked it: "↳ linked to {Goal name}" in gold. Click to change or unlink. Hidden entirely when AI found no link — do not prompt user to categorize. |
| Actions | `[ ✓ Approve ]` (dark button) and `[ ✕ ]` (ghost). Keyboard: Enter approves, Esc dismisses (only when focused). |

### 5.5 Inline edit

- Click body text → becomes an input with `border.focus` dashed border, background tinted `#fffdf9`.
- Hint text below: "Enter to save · Esc to cancel".
- On Enter: save; AI re-parses time and priority from the new text.
- Time, priority, and goal are not surfaced as separate fields — they are parsed from the body text. Exception: priority can be overridden via the label click because sometimes the phrasing is ambiguous.

### 5.6 Card types (Phase 2)

- `task` — new task extracted
- `workout` — exercise logged
- `meal` — food/water logged
- `mood` — mood/energy captured
- `sleep` — sleep data
- `mental` — focus/meditation session
- `event` — generic event

Each type has a distinct uppercase label but the card anatomy is identical. Domain-specific fields are parsed from text, not shown as form fields. Rich editing of structured fields moves to per-domain pages in Phase 3.

### 5.7 Empty state

"No pending suggestions" in `text.dim` italic. No illustration.

## 6. Page: Today

Default landing. Witness framing (§1.1) is strict here.

### 6.1 Layout

```
┌────────────────────────────────┬──────────┐
│ Top nav                        │          │
├────────────────────────────────┤   Rail   │
│                                │          │
│  TUESDAY · APRIL 29            │          │
│                                │          │
│  Good evening, Aasish.         │          │
│                                │          │
│  You moved 4 kilometres. You   │          │
│  finished the auth work you    │          │
│  started yesterday. You slept  │          │
│  a little short last night.    │          │
│                                │          │
│  That's a good amount of day.  │          │
│                                │          │
│  What are you carrying         │          │
│  from today?                   │          │
│                                │          │
│  [ Write tonight's entry → ]   │          │
│  [ Just log something ]        │          │
│                                │          │
│  ──────────────────────────    │          │
│  WHAT YOU'VE BEEN TENDING TO   │          │
│                                │          │
│  Ship Jarvis MVP               │          │
│  — worked on this 3 days       │          │
│    this week                   │          │
│                                │          │
│  Run 5k < 25min                │          │
│  — 2 runs this week, felt      │          │
│    steady                      │          │
│                                │          │
└────────────────────────────────┴──────────┘
```

### 6.2 Content blocks

| Block | Typography | Rules |
|---|---|---|
| Date eyebrow | `label.micro`, uppercase | Always present |
| Greeting | `heading.display`, Fraunces | "Good evening / morning / afternoon, {name}." |
| Narration | `body.serif` 15px | 1–3 sentences. AI-generated from today's captured data. Effort language, not achievement. |
| Affirmation | `body.serif.italic` 14px | One sentence. Unconditional. "That's a good amount of day." / "Today had its weight." |
| Question | `body.serif` 14px | One sentence, always a question. "What are you carrying?" |
| Primary CTA | Dark button | "Write tonight's entry →" |
| Secondary CTA | Ghost button | "Just log something" — opens mini capture (future phase) |
| Tending block | label + serif list | Goals described by recent effort, never by % or status. No progress bars. |

### 6.3 Rail on Today

Default enabled: `yesterday`, `body_today`, `week_question`.

Explicitly excluded from defaults (even if user enables): `patterns` (warnings don't belong on landing per §1.1). User can still override and add patterns; we won't prevent it.

### 6.4 Push-level adaptation

| Level | Narration example | Affirmation |
|---|---|---|
| 1 | "You moved 4km. You slept a little short." | "That's a good amount of day." |
| 3 | "You moved 4km — less than yesterday. You slept 6h 40 again." | "Still, the day had weight." |
| 5 | "You moved 4km — half your target. You slept 6h 40, and told yourself Sunday you wanted 7.5." | (skipped — affirmation lands as hollow at L5) |

## 7. Page: Journal

The heart of Phase 2.

### 7.1 Layout

```
┌────────────────────────────────┬──────────┐
│ Top nav                        │          │
├────────────────────────────────┤   Rail   │
│                                │          │
│  TUESDAY · APRIL 29            │          │
│                                │          │
│  How was today?                │          │
│                                │          │
│  [  writing area              ]│          │
│  [                             ]│          │
│  [                             ]│          │
│  [                             ]│          │
│                                │          │
│  ──────────────────────────    │          │
│  Autosaving      [ Save & extract ]       │
│                                │          │
└────────────────────────────────┴──────────┘
```

### 7.2 Writing area

- Full-width within main column. Minimum height 280px, grows with content.
- Typography: Fraunces 15px, line-height 1.7, `text.secondary`.
- Placeholder: "Start writing…" in `text.dim` italic.
- No chrome. No toolbar. No word count in the body area (footer only if on).
- Autosave every 3 seconds of idle typing, debounced. Footer shows "Autosaving" or "Saved · 2m ago".

### 7.3 Save & extract

- Primary button "Save & extract". Triggers synchronous AI extraction (3–5s per LLM layer).
- During extraction: button shows "Thinking…" with disabled state. Rail shows a subtle "..." in the "Open loops" widget.
- On completion: extracted items appear in the bell. A brief inline notice slides in below the editor: "Jarvis found 3 things to review →" (gold link text pointing to the bell). Notice auto-dismisses after 8s or on click.
- No stacking toasts — if the user saves again while a notice is present, the notice updates its count and resets its timer.

### 7.4 Rail on Journal

Default enabled: `yesterday`, `open_loops`, `patterns`, `week_question`.

### 7.5 Push-level adaptation — `open_loops` widget

| Level | Example |
|---|---|
| 1 | "You mentioned calling amma earlier this week." |
| 3 | "You said you'd call amma Sunday — haven't seen it logged." |
| 5 | "Tuesday: 'I'll call amma today.' Wednesday: 'Tomorrow.' Still unlogged." |

## 8. Page: Goals (Phase 2)

### 8.1 Layout

Main column, list of goal cards. Rail on right.

### 8.2 Goal card

```
┌────────────────────────────────────────────┐
│ Ship Jarvis MVP                            │
│                                            │
│ Finish an MVP Aasish would use nightly     │
│                                            │
│ Started: Apr 22 · Target: Jun 1            │
│                                            │
│ Worked on this 3 days this week            │
│                                            │
│ [ Open ] [ · · · ]                         │
└────────────────────────────────────────────┘
```

- No % progress number on the card (witness framing).
- "Worked on this 3 days this week" comes from recent entries mentioning the goal or linked tasks.
- Detail view (clicked into) *may* show a progress indicator for goals with clear numeric targets (e.g., weight, run time). Soft goals (e.g., "ship MVP") never do.

### 8.3 Create goal

- "+ New goal" button at top of list.
- Single textarea input: "What are you working toward?" AI extracts: name, description, optional deadline, category.
- Pre-filled draft appears as an editable card. User can adjust or approve.

### 8.4 Rail on Goals

Default enabled: `open_goals`, `momentum`, `related_entry`, `jarvis_memory`.

## 9. Page: Progress (Phase 2)

A single destination for "how have I been doing across domains". This is where harder numbers live — opted into by visiting.

### 9.1 Sections

1. **This week's consistency** — forgiving bar chart. Days with any log = filled. No streak language; call it "consistency".
2. **By domain** — sleep, move, mood, focus, nutrition. Each with a small trend sparkline + current-week summary.
3. **Goal momentum** — each goal with a trend ribbon showing effort over the last 4 weeks.

### 9.2 Tone

Even on Progress, we don't grade. "You logged sleep 5 of 7 days" is data. No "missed 2 days" framing. No red days. Sunday off is a design choice, not an absence.

### 9.3 Rail on Progress

Default enabled: `patterns`, `momentum`, `streak`.

## 10. Page: Weekly Summary (Phase 2)

### 10.1 Layout

Generated each Sunday. Top of page: "Your week" + date range. Fraunces headline.

### 10.2 Content blocks

1. **Narrative paragraph** — 3–5 Fraunces sentences synthesizing the week's entries.
2. **Patterns noticed** — 2–4 bullet observations (same as rail `patterns` widget, but fuller).
3. **Wins** — 2–3 things you did (no "achievements" language). If the user had a sparse week, this section is replaced by "Quiet week — that's allowed too." No fabricated wins.
4. **This week's question** — a reflection prompt rotating into the rail for the following week.
5. (Phase 4, L3+) **Something Jarvis is curious about** — one hard question drawn from recurring themes.

Fallback: if a user has fewer than 3 journal entries in the week, the summary shortens to just the narrative paragraph + question. No patterns, no wins — not enough signal.

### 10.3 Rail on Weekly Summary

Default enabled: `related_entry`, `jarvis_memory`, `week_question`.

## 11. Phase 3 — Directional Sketches

These are loose; we will re-design them in detail when the phase begins. The goal here is to verify the design system scales.

### 11.1 Tasks page (Track)

- List of tasks grouped by: Today · This week · Later · No date.
- Each task: same anatomy as bell card (text is the task, HIGH label if applicable, goal link if applicable).
- Add task inline at top of a group: "+ new task" → input.
- Clicking a task opens a detail drawer on the right (replaces rail temporarily) with structured fields: priority override, explicit due date, linked goal picker, notes, linked journal entries.

### 11.2 Daily Planner page (Plan)

- Timeline for the current day. Calendar events + Jarvis-suggested task blocks.
- Empty slots invite capture: tap to add a task or block.
- Jarvis' proposed plan shown as ghosted blocks until approved → filled.
- Rail widgets: `tomorrow_calendar`, `open_loops`, `body_today`.

### 11.3 Telegram integration surface

- Settings → Integrations → Telegram. QR code to link account.
- All Telegram input lands as `input_source` records; AI extracts into the bell like journal entries do.
- No page UI — flow is terminal from Telegram itself. Rail on Today may show `recent_captures` widget listing last 3 Telegram messages captured today.

## 12. Phase 4 — Directional Sketches

### 12.1 Chat (Reflect)

- Conversational interface replacing the static Journal page? No — **lives alongside** Journal. User can write long-form in Journal or talk in Chat; both become input sources.
- Layout: main column is a message list. Bottom-fixed input. Rail still on the right.
- Each Jarvis message can offer inline actions ("Add this as a task", "Remember this").

### 12.5 Journal Conversational Search

- Fully designed in [`2026-05-02-journal-history-design.md`](2026-05-02-journal-history-design.md) §5.
- "Search" on the Journal date strip flips the rail into conversational search mode ("Ask Jarvis").
- NL queries, result cards with highlighted snippets, AI synthesis, toggle-click to view entries.
- Backend: FTS5 keyword search first, embedding-based semantic search later.
- Mockups preserved in `.superpowers/brainstorm/43303-1777699949/content/`.

### 12.2 Voice capture

- Floating capture button bottom-right on Today and Journal.
- Press → records; release → transcribes + extracts.
- Same bell flow as journal save.

### 12.3 Specialized coaches

- Each coach gets a sub-page under Track (e.g., Track → Fitness → Coach).
- Coach pages use the same shell and rail. Content is dialogue-driven.
- Coach personas adhere to §1.3 push level — at L5 fitness coach may challenge plateaus; at L1 it celebrates any movement.

### 12.4 Push level settings

- Settings → Push level slider (1–5).
- Left label: "Gentle — Jarvis witnesses."
- Right label: "Rigorous — Jarvis holds me to my word."
- Live preview: a sample Today narration below the slider updates as you drag, showing what that level sounds like.

## 13. Components — Concrete Specs

This section is the implementation contract for Phase 2.

### 13.1 Button

```
Primary
  bg: text.primary (#2d2a26)
  color: bg.page (#faf7f2)
  padding: 9–11px 18–22px
  radius: 5–6px
  font: Inter 12px weight 500
  hover: bg lightens to #3d3a34
  active: bg darkens to #1f1d1a

Ghost
  bg: transparent
  color: text.muted
  border: 1px solid border.default
  padding: 9–11px 14–18px
  radius: 5–6px
  hover: bg → bg.chip
```

### 13.2 Input (inline edit)

```
Resting
  (not rendered — click body text enters edit)

Editing
  bg: #fffdf9
  border: 1px dashed border.focus
  radius: 4px
  padding: 6px 8px
  caret: gold, blinking
  hint below: label.small italic, text.dim — "Enter to save · Esc to cancel"
```

### 13.3 Card (bell, goal, suggestion)

```
bg: bg.card
border: 1px solid border.default
radius: 8px
padding: 14px 16px
internal gap: 10px

Variants
  high-priority: border-left 3px solid accent.red
  selected/editing: border 1px solid border.focus
```

### 13.4 Chip / pill

```
Tag pill (metadata)
  bg: bg.chip
  color: text.muted
  padding: 1–2px 6–8px
  radius: 8–14px
  font: Inter 9–10px

Prompt chip (future — journal prompts)
  bg: bg.card
  border: 1px solid border.default
  radius: 14px
  padding: 4px 10px
  hover: border → border.focus
```

### 13.5 Rail section

```
label
  label.micro, text.dim
  margin-bottom: 8px

body
  as appropriate to widget
  line-height: 1.5–1.6

gap between sections: 18–22px
```

### 13.6 Progress bar (used sparingly — detail views only, per §1.1)

```
height: 2–3px
track: accent.gold.pale
fill: accent.gold
radius: 1–2px
```

### 13.7 Bell dropdown

```
width: 380px
max-height: 560px (scroll beyond)
bg: bg.card
border: 1px solid border.default
radius: 8px
shadow: shadow.floating
padding: 0 (items handle their own)

item separator: 1px solid border.subtle
```

## 14. Accessibility

- Color contrast: body text ≥ 7:1 (`text.primary` on `bg.page` passes). Secondary text ≥ 4.5:1.
- All interactive elements focusable via keyboard. Focus ring: `2px solid accent.gold`, 2px offset.
- Enter/Space activate buttons and cards. Escape dismisses modals and cancels inline edits.
- Bell dropdown traps focus when open.
- Inline-edited text is announced via `aria-live="polite"` on save.
- Rail edit mode reordering: arrow keys move selected widget up/down with `aria-grabbed`.
- Witness-framing copy is not just visual — screen reader label on Today's narration uses the same tone.
- Min tap target 44×44 on mobile.

## 15. Migration from current Phase 1 UI

Phase 1 shipped with a 3-panel layout (`AppLayout.tsx`), a 48px left nav, and a 72px right review panel. That layout is superseded:

| Current | New |
|---|---|
| Left nav (48px) | Removed. Top nav replaces it. |
| Right "Review" panel | Becomes companion rail (260px). "Review" destination removed; bell takes over. |
| Blue focus colors (`blue-50`, `blue-700`) | Replaced with gold/dark tokens. No blue anywhere. |
| `gray-*` palette | Replaced with warm token palette. |
| Inter-only | Inter + Fraunces. |
| Plain white cards | Warm off-white page, white cards, rail in slightly cooler off-white. |

Implementation order for Phase 2 UI work:
1. Token installation (Tailwind config → add custom palette, Fraunces font loading).
2. New `AppShell` component replacing `AppLayout`.
3. Top nav with verb dropdowns.
4. Companion rail component + widget framework + Phase 2 widget set.
5. Bell dropdown component.
6. Today page.
7. Journal page.
8. Goals page (replacing placeholder).
9. Progress page (new).
10. Weekly summary page (new).
11. Settings → Push level slider (can land in Phase 2 or defer to Phase 4).

## 16. Paper artboards (deliverables after spec approval)

After user approves this spec, the following artboards get built in Paper and linked from here:

| Artboard | Fidelity | Purpose |
|---|---|---|
| 00 · Tokens | High | Color swatches, type scale, spacing grid |
| 01 · Shell | High | Top nav, main column, rail — resting state |
| 02 · Today | High | Full page with rail |
| 03 · Journal (empty) | High | Page in resting state |
| 04 · Journal (writing) | High | With content, autosave indicator |
| 05 · Bell dropdown | High | Dropdown with 3 cards, different states |
| 06 · Bell drawer | High | Full-view 480px |
| 07 · Rail — resting + edit mode | High | Side by side |
| 08 · Goals list | High | Full page |
| 09 · Progress | Medium | Key sections, not every detail |
| 10 · Weekly summary | Medium | Hero + sections |
| 11 · Phase 3 — Tasks page | Sketch | Directional only |
| 12 · Phase 3 — Daily Planner | Sketch | Directional only |
| 13 · Phase 4 — Chat | Sketch | Directional only |
| 14 · Push-level settings | Sketch | Slider + live-preview narration |

## 17. Open questions to revisit before Phase 2 build

None blocking. Items to keep in mind but not block design spec approval:

1. **Extraction result toast vs inline feedback.** The Save & extract button shows "Thinking…" — do we also show a subtle rail animation during extraction, or just the button state? Decide during implementation.
2. **Widget relevance ranking.** Phase 2 can ship with a hardcoded `defaultPriority` per widget. Phase 3+ may introduce ML-driven per-user relevance. Punt.
3. **Prompt chips on Journal.** We explicitly did not add them (kept the page pure). Leave as an option for Phase 2.5 if users find the blank page hard to start with.
4. **"Just log something" CTA target.** On Today. In Phase 2 can route to Journal. In Phase 4, opens a mini capture modal.

---

*End of spec. Next: user review, then Paper artboards, then Phase 2 implementation plan.*
