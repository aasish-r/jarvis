# AI Reasoning Display

## Design Decisions

### Reasoning Rail Active State (Sketch 010, Winner C)
The reasoning rail (right 260px column) transforms from a placeholder into a structured timeline when a proposal is active.

### Strategy Card (Top of rail content)
- **Style:** Gold-tinted gradient background (`rgba(200, 155, 99, 0.08)` → `0.03`), `accent-gold-pale` border.
- **Label:** "✦ Day Strategy" — 9px uppercase, gold, with sparkle icon.
- **Content:** 1-2 sentence overview of the AI's approach to the day (e.g., "Deep work first while energy is high. Exercise catches up on weekly deficit."). 12px, `text-secondary`, 1.5 line-height.
- **Purpose:** Gives the user a quick "why" before diving into per-block reasoning.

### Timeline Reasoning (Scrollable middle section)
- **Layout:** Vertical timeline with a 2px connector line (`border-subtle` color) running down the left side, 20px left padding.
- **Dots:** 10px gold circles (`accent-gold`) with 2px border matching `bg-rail`, positioned at `left: -17px` (centered on the connector line). Each dot represents one proposed block.
- **Items:** Each entry has a title (11px, 500 weight, `text-primary`) + time range (9px, `text-dim`) on one line, then reasoning text (11px, `text-secondary`, 1.4 line-height) below.
- **Accepted state:** Dot turns green (`#22c55e`), item fades to 60% opacity.
- **Rejected state:** Item removed from timeline.

### Highlight Linking (Bidirectional)
- **Block → Rail:** Hovering a proposed block on the grid highlights its corresponding timeline item (gold border `0 0 0 1px accent-gold`, smooth scroll into view).
- **Rail → Block:** Hovering a timeline item highlights its corresponding grid block (`box-shadow: 0 0 0 2px accent-gold`).
- **Implementation:** `data-block` and `data-for` attributes link the two directions. `mouseenter`/`mouseleave` events toggle highlight classes.

### "Not Scheduled" Section
- **Position:** Below the timeline, separated by a dashed border-top.
- **Title:** "Not scheduled" — 9px uppercase, `text-dim`.
- **Items:** Each skipped task with a `—` prefix, then task name + estimate + reason (10px, `text-muted`).
- **Purpose:** Makes AI judgment transparent. Per D-09, the LLM decides what to skip, and the reasoning is visible.

### Guidelines Projection (Pinned bottom)
- **Position:** Pinned at the bottom of the rail, separated by solid border-top. Never scrolls away.
- **Title:** "Guidelines (if accepted)" — 9px uppercase, `text-dim`.
- **Rows:** Each guideline as: label (10px, 70px width) + progress bar (4px, flex) + value text (9px, 50px, right-aligned).
- **Bar colors:** Gold for in-progress, green for met, red for exceeded.
- **Purpose:** Shows the projected guideline impact of approving the proposal. Updates live as blocks are accepted/rejected.

## CSS Patterns

```css
/* Strategy card */
.strategy-card {
  background: linear-gradient(135deg, rgba(200, 155, 99, 0.08), rgba(200, 155, 99, 0.03));
  border: 1px solid var(--color-accent-gold-pale);
  border-radius: var(--radius-md);
  padding: 12px 14px;
  margin-bottom: 16px;
}
.strategy-label {
  font-size: 9px;
  font-weight: 600;
  color: var(--color-accent-gold);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 6px;
}

/* Timeline */
.timeline {
  position: relative;
  padding-left: 20px;
}
.timeline::before {
  content: '';
  position: absolute;
  left: 6px;
  top: 8px;
  bottom: 8px;
  width: 2px;
  background: var(--color-border-subtle);
  border-radius: 1px;
}
.timeline-dot {
  position: absolute;
  left: -17px;
  top: 12px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--color-accent-gold);
  border: 2px solid var(--color-bg-rail);
}
.timeline-dot-accepted { background: #22c55e; }

.timeline-item {
  position: relative;
  padding: 8px 12px;
  margin-bottom: 4px;
  border-radius: var(--radius-md);
  font-size: 11px;
  line-height: 1.4;
  color: var(--color-text-secondary);
  transition: all 0.2s;
  cursor: pointer;
}
.timeline-item:hover { background: var(--color-bg-card); }
.timeline-item.highlighted {
  background: var(--color-bg-card);
  box-shadow: 0 0 0 1px var(--color-accent-gold);
}

/* Guidelines projection */
.guidelines-section {
  padding: 12px 16px;
  border-top: 1px solid var(--color-border-subtle);
  margin-top: auto;
}
.guideline-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.guideline-bar {
  flex: 1;
  height: 4px;
  background: var(--color-bg-chip);
  border-radius: 2px;
  overflow: hidden;
}
.guideline-fill { height: 100%; border-radius: 2px; transition: width 0.3s; }
.guideline-fill-gold { background: var(--color-accent-gold); }
.guideline-fill-green { background: #22c55e; }
```

## HTML Structures

```html
<!-- Reasoning rail active state -->
<div class="rail">
  <div class="rail-cta">
    <button class="plan-btn plan-btn-replan">↻ Replan</button>
  </div>
  <div class="rail-content">
    <div class="strategy-card">
      <div class="strategy-label">✦ Day Strategy</div>
      <div class="strategy-text">Deep work first while energy is high...</div>
    </div>

    <div class="rail-section-title">Schedule reasoning</div>
    <div class="timeline">
      <div class="timeline-item" data-for="block-1">
        <div class="timeline-dot"></div>
        <div class="timeline-item-header">
          <span class="timeline-item-title">Deep work</span>
          <span class="timeline-item-time">10:00–12:00</span>
        </div>
        P1 task, morning energy maximizes focus.
      </div>
      <!-- ... more items -->
    </div>

    <div class="skipped-section">
      <div class="skipped-title">Not scheduled</div>
      <div class="skipped-item">Write tests (30m) — day full; deferred</div>
    </div>
  </div>

  <div class="guidelines-section">
    <div class="guidelines-title">Guidelines (if accepted)</div>
    <!-- guideline rows -->
  </div>
</div>
```

## What to Avoid

- **Flat borderless list** — tested in Variant A (010), was scannable but lacked visual structure. Without the timeline connector, the chronological relationship between items wasn't obvious.
- **Individual bordered cards per block** — tested in Variant B (010), felt heavy with 4-5 cards stacking. The gold left-border on each card competed with the grid blocks' own gold borders.
- **Reasoning duplicated inside blocks** — tested in Variant C (009, expand tray), duplicated the rail content. Reasoning belongs in one place (the rail) for scannability.

## Origin
Synthesized from sketch: 010
Source files available in: sources/010-reasoning-rail-active/
