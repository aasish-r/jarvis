---
sketch: "009"
name: accept-reject-ui
question: "How do per-block accept/reject buttons interact with bulk approval and the feedback modal?"
winner: "B"
tags: [planner, ai-proposal, interaction, accept-reject, phase-11]
---

# Sketch 009: Accept/Reject UI

## Design Question
What's the right interaction pattern for approving or rejecting individual AI-proposed blocks? How does bulk approval coexist with per-block control? And when a user rejects, how does the optional "why?" feedback feel?

## How to View
open .planning/sketches/009-accept-reject-ui/index.html

## Variants
- **A: Inline Buttons (Always Visible)** — "✓ Accept" and "✕ Reject" text buttons always visible inside each proposed block. Clear, no discovery problem. Trade-off: takes vertical space inside blocks.
- **B: Hover Icons (Compact)** — Small circular ✓/✕ icons appear on hover (right side of block). Block content stays clean until you interact. Trade-off: requires hover to discover actions.
- **C: Click-to-Expand Tray** — Click a proposed block to expand it with an action tray (Accept / Edit / Reject) plus inline reasoning quote. Most information-dense per interaction. Trade-off: extra click to start.

## What to Look For
1. **Try accepting and rejecting blocks** — each has a live animation
2. **Try "Approve All"** — all blocks solidify simultaneously
3. **Hover reasoning cards** in the right rail — they highlight the corresponding grid block
4. **On reject**, a feedback modal appears (optional "why?") — does this feel intrusive or natural?
5. **Counter pill** in the bulk bar updates as you approve blocks
6. **Variant C**: click blocks to expand the action tray — does the inline reasoning quote help, or does it duplicate the rail?
