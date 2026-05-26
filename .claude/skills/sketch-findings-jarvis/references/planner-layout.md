# Planner Layout & Structure

## Design Decisions

### Three-column layout (breaks single-rail pattern)
The planner uses a unique three-column layout unlike every other page in Jarvis:
- **Left rail (240px):** Task source — urgency-tiered unscheduled tasks as draggable chips
- **Center (flex):** Time grid — vertical axis, 48px compact rows, 8am–10pm range
- **Right rail (260px):** AI reasoning cards + guidelines progress

This breaks the existing `AppShell` pattern (which renders `<main> + <CompanionRail>` on the right). The planner page needs a custom layout variant — conditionally render the left rail only on `/planner`.

### Why three columns won over alternatives
- Single right rail (enriched): stacked too much vertically — tasks, reasoning, guidelines all competing
- Single right rail (split pane): better separation but task list too cramped at 300px shared
- Left tasks + Right reasoning: cleanest separation of "act" (left) from "think" (right), grid stays dominant center

### Time grid
- **Row height:** 48px (compact). Prioritized density for "focused workbench" feel — more hours visible without scrolling.
- **Visible range:** 8am–10pm (14 hours). No dynamic range detection in v1.
- **Snap interval:** 30-minute grid lines (dashed at :30, solid at :00).
- **Current time:** Red 2px horizontal line + 10px red dot at left edge. High contrast against the warm palette.
- **Scroll behavior:** Auto-scroll to now-line minus 80px offset on load.

### Left rail structure (top to bottom)
1. **Time budget bar** — "4h 15m / 6h" label + 4px progress bar. Gold when OK, amber when 80%+, red when over.
2. **Collapsible urgency sections:**
   - Overdue (red label, red left-border on chips)
   - Due Today (gold label, gold left-border on chips)
   - Upcoming (neutral label, no left-border)
3. **Section headers** show: chevron + label + total time + task count badge
4. **Task chips** show: drag-dots (on hover) + priority dot + title + est. time pill + effort category + due badge

### Right rail structure (top to bottom)
1. **"Jarvis's reasoning" title**
2. **Reasoning cards** — Day Strategy, per-task urgency/blocking rationale, capacity notes
3. **Guidelines progress** (pinned to bottom via `margin-top: auto`) — progress bars + rule check/✗

## CSS Patterns

### Three-column shell
```css
.planner-shell { display: flex; height: calc(100vh - topnav-height); overflow: hidden; }
.rail-left { width: 240px; min-width: 240px; border-right: 1px solid var(--color-border-default); background: var(--color-bg-rail); }
.planner-main { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.rail-right { width: 260px; min-width: 260px; border-left: 1px solid var(--color-border-default); background: var(--color-bg-rail); }
```

### Time budget bar
```css
.time-budget { padding: 12px 12px 10px; border-bottom: 1px solid var(--color-border-subtle); }
.budget-bar { height: 4px; background: var(--color-border-subtle); border-radius: 2px; overflow: hidden; }
.budget-fill.ok { background: var(--color-accent-gold); }
.budget-fill.warning { background: #d97706; }
.budget-fill.over { background: var(--color-accent-red); }
```

### Urgency section headers
```css
.section-header { display: flex; align-items: center; gap: 6px; padding: 4px; cursor: pointer; }
.section-label.overdue { color: var(--color-accent-red); }
.section-label.today { color: var(--color-accent-gold); }
.section-label.upcoming { color: var(--color-text-dim); }
```

### Enriched task chips
```css
.task-chip { background: var(--color-bg-card); border: 1px solid var(--color-border-default); border-radius: var(--radius-md); padding: 8px 10px; cursor: grab; }
.task-chip:hover { border-color: var(--color-accent-gold-soft); box-shadow: var(--shadow-sm); }
.task-chip.overdue { border-left: 2.5px solid var(--color-accent-red); }
.task-chip.today-due { border-left: 2.5px solid var(--color-accent-gold); }
.chip-est { font-size: 9px; padding: 2px 5px; background: var(--color-bg-chip); border-radius: var(--radius-full); }
```

## HTML Structures

### Page shell
```html
<div class="planner-shell">
  <div class="rail-left">
    <TimeBudgetBar />
    <TaskSections />  <!-- scrollable -->
  </div>
  <div class="planner-main">
    <PlannerHeader />  <!-- day nav + date + today pill -->
    <TimeGrid />       <!-- scrollable -->
  </div>
  <div class="rail-right">
    <ReasoningCards />
    <GuidelinesProgress />  <!-- pinned bottom -->
  </div>
</div>
```

## What to Avoid
- **Single right rail for everything** — too much vertical stacking, reasoning gets buried below fold
- **Hour grouping labels** (Morning/Afternoon/Evening) — tested in v1 Variant C, added visual noise without actionable benefit
- **64px or 80px rows** — too spacious for "focused workbench" intent; user scrolls too much to see the day
- **Standard single-column page width (640px)** — planner needs full viewport width to fit grid + both rails

## Origin
Synthesized from sketches: 004 (v1 → v2 → v3 synthesis)
Source files available in: sources/004-planner-grid-layout/
