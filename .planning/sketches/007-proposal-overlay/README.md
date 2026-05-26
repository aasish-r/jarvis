---
sketch: "007"
name: proposal-overlay
question: "How do AI-proposed blocks visually distinguish from committed blocks on the same time grid?"
winner: "B"
tags: [planner, ai-proposal, overlay, blocks, phase-11]
---

# Sketch 007: Proposal Overlay

## Design Question
How should AI-proposed blocks appear on the time grid alongside committed blocks? The proposed blocks need to be clearly distinguishable (not committed yet) while still feeling like they belong on the grid. They need accept/reject affordances without cluttering the layout.

## How to View
open .planning/sketches/007-proposal-overlay/index.html

## Variants
- **A: Dashed + Translucent** — Dashed gold border + translucent gold fill. "✦ proposed" badge in gold text. Accept/reject circular buttons appear on hover (top-right). Minimal footprint when not interacting.
- **B: Striped + Badge** — Diagonal stripe pattern + floating "AI" badge above the block (gold pill). Accept/reject text buttons always visible inside the block. More explicit labeling.
- **C: Ghost + Pulse** — Same card styling as committed blocks but at 55-85% opacity with a gentle pulse animation. "proposed" label with animated dot at bottom. Accept/reject appear on hover. Most subtle — relies on motion to signal "pending."

## What to Look For
1. **Instant recognition**: Can you immediately tell which blocks are proposed vs committed at a glance?
2. **Visual weight**: Do proposed blocks feel appropriately "lighter" than committed blocks, or do they compete?
3. **Grid readability**: Does the grid still read well with both types, or does the overlay styling create noise?
4. **Accept/reject discoverability**: Are the approve/reject controls obvious enough? Try hovering on blocks.
5. **Bulk approve bar**: Does the sticky bar at the top feel natural, or should it be elsewhere?
