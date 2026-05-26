# Planner Blocks & Interactions

## Design Decisions

### Card-style blocks (Variant A winner)
Task blocks and GCal events are **floating cards** on the time grid, not inline/full-width bars. They have:
- Rounded corners (`var(--radius-md)`)
- Small gap from grid edges (4px inset)
- Clear visual separation from the grid lines beneath them

### Task blocks vs GCal differentiation
| Property | Task Block | GCal Event |
|----------|-----------|------------|
| Background | `var(--color-bg-card)` (white) | `#f8f8f8` (light gray) |
| Border | `1px solid var(--color-accent-gold-pale)` | `1px solid #e8e8e8` |
| Left border | `3px solid var(--color-accent-gold)` | `3px solid #bdbdbd` |
| Title weight | `font-weight: 500` | `font-weight: 400` |
| Title color | `var(--color-text-primary)` | `var(--color-text-muted)` |
| Resize handle | Yes (bottom) | No |
| Drag cursor | `cursor: pointer` (moveable) | `cursor: default` (fixed) |

The distinction is **immediate** — gold = yours, gray = external constraint.

### Hover state
```css
.grid-block:hover { box-shadow: var(--shadow-md); transform: translateY(-1px); }
```
Subtle lift effect signals interactivity without being distracting.

### Resize handle
- Position: absolute bottom of block, centered horizontal bar
- Resting: `var(--color-border-default)` (barely visible)
- On block hover: turns `var(--color-accent-gold)` (discoverable but not heavy)
- Cursor: `ns-resize`
- Width: 20px centered bar, 2px height, 1px border-radius

### Drop target (drag-over state)
```css
.drop-highlight {
  background: rgba(200, 155, 99, 0.1);
  border: 2px dashed var(--color-accent-gold-pale);
  border-radius: var(--radius-md);
}
```
Shows "Drop here · 11:30–12:00" label inside. Time label helps user confirm the target slot. Dashed gold outline matches the task-block accent.

### Block content layout
- **Title:** 11-12px, font-weight 500, truncated with ellipsis
- **Time:** 9-10px, `var(--color-text-dim)`, "9:00 – 10:30am" format
- **Effort badge** (optional): 9px pill with effort category (e.g., "deep", "shallow")

## CSS Patterns

### Base block
```css
.grid-block {
  position: absolute;
  left: 52px; right: 8px;  /* inset from hour labels and right edge */
  border-radius: var(--radius-md);
  padding: 6px 10px;
  font-size: 11px;
  overflow: hidden;
  cursor: pointer;
  transition: all 0.15s ease;
}
```

### Resize handle
```css
.resize-handle {
  position: absolute; bottom: 0; left: 12px; right: 12px;
  height: 5px; cursor: ns-resize;
  display: flex; align-items: center; justify-content: center;
}
.resize-handle::after {
  content: ''; width: 20px; height: 2px;
  border-radius: 1px; background: var(--color-border-default);
}
.grid-block:hover .resize-handle::after { background: var(--color-accent-gold); }
```

## What to Avoid
- **Bar style (gradient fills)** — tested as Variant B, felt too integrated with the grid; lost the "grabbable object" affordance
- **Inline/full-width blocks** — tested as Variant C, highest density but felt like a traditional calendar rather than a workbench with draggable objects
- **No visual task/GCal differentiation** — must be instant and color-based, not just labels
- **Prominent resize handles at rest** — they compete with block content; should appear on hover only

## Origin
Synthesized from sketches: 005
Source files available in: sources/005-block-styles/
