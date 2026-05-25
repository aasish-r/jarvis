---
sketch: 005
name: block-styles
question: "What should scheduled task blocks and GCal events look like on the grid? How do they differentiate?"
winner: "A"
tags: [blocks, components, interaction]
---

# Sketch 005: Block Styles

## Design Question
What visual treatment makes task blocks feel like "yours to move" while GCal events feel like "fixed constraints"? How do resize handles and drag-over states communicate interactivity?

## How to View
open .planning/sketches/005-block-styles/index.html

## Variants
- **A: Card Style** — White card with gold left-border for tasks, gray border for GCal. Rounded corners, shadow on hover, visible resize handle bar at bottom. Most visually distinct from the grid.
- **B: Bar Style** — Filled gradient bars with thin left indicator stripe. Compact single-line layout with duration on the right. Less card-like, more integrated with the grid. Lower visual weight.
- **C: Inline / Full-width** — Blocks span full column width touching grid lines. Color stripe on left edge only. Highest information density, most calendar-like. Closest to Google Calendar's visual language.

## What to Look For
- Use the Normal / Hover / Drop Target buttons to see interactive states
- Does the task vs GCal distinction feel immediate without reading labels?
- Are resize handles discoverable but not visually heavy?
- Does the drop-target highlight (dashed gold outline) feel inviting for drag-and-drop?
- Which style makes a busy day (5+ blocks) most scannable?
