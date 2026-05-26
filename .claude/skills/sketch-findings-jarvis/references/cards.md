# Guideline Card

## Design Decisions

Two-line card, `bg-bg-card` with a `border-border-default` 1px border, 16px padding, 6px radius. Hover state: border swaps to `accent-gold-soft`.

### Layout (Variant A — winner)

Three columns in a CSS grid: `[title-block] [right-cluster] [overflow-menu]`. Title block contains the card title (one line, `text-sm font-medium text-text-primary`) and a one-line summary (`text-xs text-text-muted`). Right cluster contains dow chips followed by the soft/hard pill. Overflow menu is a single `⋯` button with the `muted-cta` style.

### Hard guideline emphasis

Hard guidelines (i.e. `is_hard: true`) get a 3px `var(--color-accent-red)` left border in addition to the explicit `pill-hard` pill. This is the ambient signal — the pill is the explicit signal. Picked because hard guidelines are stricter than soft ones and a thin red strip reads as "important" without being alarming.

### dow chips

Inline pill-shaped row of seven 16px circles in `MTWTFSS` order. Active days get `var(--color-accent-gold)` background; inactive days are `bg-chip` with `text-text-dim` text. Picked over a text label like "Weekdays" because:
1. It's the same vocabulary as the modal's chip picker (D-13)
2. It encodes any combination, not just the named shortcuts
3. It scales cleanly to multiple guidelines without adding a separate column

### Soft / hard pill (D-08, click-to-toggle)

Pill is `border-radius: 9999px`, 22px tall, with kind-specific styling:
- Soft: `bg-chip` background, `text-muted` text, `border-default`
- Hard: `rgba(194, 90, 62, 0.10)` background, `accent-red` text, `accent-red`-tinted border

Click toggles `is_hard` with optimistic update; PATCH `/api/guidelines/{id}`.

## CSS Patterns

```css
.card {
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-default);
  border-radius: var(--radius-md);
  padding: 16px;
  transition: border-color 0.15s ease;
}
.card:hover { border-color: var(--color-accent-gold-soft); }
.card.is-hard { border-left: 3px solid var(--color-accent-red); }

.gl-card {
  display: grid;
  grid-template-columns: 1fr auto auto;
  gap: 12px;
  align-items: center;
}
.gl-card .title-block .summary {
  font-size: 12px; color: var(--color-text-muted); margin: 2px 0 0;
}
.gl-card .right-cluster {
  display: flex; gap: 8px; align-items: center;
}
```

### dow chips
```css
.dow-chips {
  display: inline-flex; gap: 2px;
  background: var(--color-bg-chip);
  padding: 2px 4px;
  border-radius: var(--radius-full);
}
.dow-chips span {
  width: 16px; height: 16px;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 9px; font-weight: 600; color: var(--color-text-dim);
  border-radius: var(--radius-full);
}
.dow-chips span.on {
  background: var(--color-accent-gold);
  color: var(--color-text-oncard-dark);
}
```

### Pill
```css
.pill {
  display: inline-flex; align-items: center;
  height: 22px; padding: 0 10px;
  border-radius: var(--radius-full);
  font-size: 11px; font-weight: 500; letter-spacing: 0.02em;
  cursor: pointer; border: 1px solid transparent;
  transition: all 0.15s ease;
}
.pill-soft {
  background: var(--color-bg-chip);
  color: var(--color-text-muted);
  border-color: var(--color-border-default);
}
.pill-soft:hover { color: var(--color-accent-red); border-color: var(--color-accent-red); }
.pill-hard {
  background: rgba(194, 90, 62, 0.10);
  color: var(--color-accent-red);
  border-color: rgba(194, 90, 62, 0.35);
}
```

## HTML Structure

```html
<div class="card gl-card" :class="{ 'is-hard': guideline.is_hard }">
  <div class="title-block">
    <p class="card-title">{{ guideline.summary }}</p>
    <p class="summary">{{ guideline.detail }}</p>
  </div>
  <div class="right-cluster">
    <span class="dow-chips">
      <!-- 7 spans, one per day; .on for active -->
    </span>
    <button class="pill pill-soft" @click="toggleHard">
      {{ guideline.is_hard ? 'hard' : 'soft' }}
    </button>
  </div>
  <button class="muted-cta">⋯</button>
</div>
```

## What to Avoid

- **Variant B (chips on bottom row):** Too tall when stacked. The "Weekdays / Every day" text label next to the chips duplicated the chips themselves.
- **Variant C (single-line):** Lost the second-line summary, which the user actually needs for scan-ability ("4h / day" alone doesn't carry meaning the same way "Deep work — 4h / day" does).

## Origin

Synthesized from sketch: 002-guideline-card
Source: `sources/002-guideline-card/`
