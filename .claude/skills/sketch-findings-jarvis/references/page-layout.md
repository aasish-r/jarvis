# Page Layout — `/guidelines`

## Design Decisions

### Phase 7 (ships now): single combined list with kind filter

- Page wrapper: `max-w-[640px] mx-auto`, matches `Goals.tsx`
- Page header: Fraunces serif `text-[22px] font-normal`, `text-text-primary`, with a `+ New guideline` text-only `accent-gold` CTA on the right
- Filter pill row immediately below header: `All · N` / `Budgets · N` / `Rules · N` chips inside a rounded `bg-bg-chip` container; active pill gets `bg-bg-card` + `shadow-sm`
- Each guideline card carries a `kind-tag` chip (uppercase, 10px, letter-spaced) so users can scan kind without the section header
- Empty state: dashed `bg-bg-edit` card with two CTA buttons (`+ Add a budget` primary, `+ Add a rule` secondary)
- Per-section empty state isn't applicable in the C variant — the filter row plus per-card kind tag obviates dual sections

### Future target (backlogged): AI prompt as primary surface

Sketch 001-D adds a persistent `ai-prompt` block at the top of the page. Resting state shows a textarea + suggestion pills; submit transitions through `thinking` → `extracted preview` (with confirm/edit/discard rows) → confirmed state. The C list remains underneath unchanged. See `sources/001-guidelines-page-layout/index.html` Variant D.

## CSS Patterns

### Page wrapper
```css
.page { max-width: 640px; margin: 0 auto; }
.page-title {
  font-family: var(--font-serif);
  font-size: 22px; font-weight: 400; letter-spacing: -0.01em; line-height: 1.2;
}
.page-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 32px; }
```

### Filter pill row
```css
.filter-row {
  display: flex; gap: 4px; padding: 4px;
  background: var(--color-bg-chip); border-radius: var(--radius-full);
  align-self: flex-start; margin-bottom: 16px; width: max-content;
}
.filter-row button {
  background: transparent; border: 0;
  padding: 6px 14px; border-radius: var(--radius-full);
  font-size: 12px; color: var(--color-text-muted); cursor: pointer;
}
.filter-row button.active {
  background: var(--color-bg-card); color: var(--color-text-primary);
  box-shadow: var(--shadow-sm);
}
```

### Kind tag (on each card)
```css
.kind-tag {
  font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em;
  color: var(--color-text-dim);
  padding: 2px 6px; border: 1px solid var(--color-border-default);
  border-radius: var(--radius-sm);
}
```

### Empty state CTA card
```css
.empty-cta {
  border: 1px dashed var(--color-border-default);
  background: var(--color-bg-edit);
  border-radius: var(--radius-lg);
  padding: 32px 24px;
  text-align: center;
}
```

## HTML Structure

```html
<div class="page">
  <div class="page-header">
    <h1 class="page-title">Guidelines</h1>
    <button class="muted-cta">+ New guideline</button>
  </div>

  <div class="filter-row">
    <button class="active">All · 4</button>
    <button>Budgets · 2</button>
    <button>Rules · 2</button>
  </div>

  <div class="card-list">
    <!-- guideline cards (see references/cards.md) -->
  </div>
</div>
```

## What to Avoid

- **Stacked sections (rejected variant A):** With a small data set, a separate "Time budgets" section header and a separate "Rules" section header creates visual hierarchy where the user mostly cares about *all my guidelines*. The filter row keeps the option but doesn't impose the split.
- **Split columns (rejected variant B):** Two-column layout looked busy with low data density and forced a horizontal-priority read. C reads top-to-bottom, naturally consistent with `Goals.tsx`.

## Origin

Synthesized from sketch: 001-guidelines-page-layout
Source: `sources/001-guidelines-page-layout/`
