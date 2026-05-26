# AI Proposal Blocks

## Design Decisions

### Proposed Block Overlay (Sketch 007, Winner B)
- **Visual pattern:** Diagonal 45-degree stripe (`repeating-linear-gradient`) at 5% gold opacity, alternating with transparent — creates a "draft/pending" signal without obscuring content.
- **Border:** 1px solid `accent-gold-soft` (not dashed — stripes handle the "pending" signal). Left border remains 3px solid `accent-gold` (same as committed blocks).
- **Floating badge:** "AI" text in a gold pill (`accent-gold` background, white text, 9px font, uppercase, full-radius) positioned absolutely at `top: -8px; right: 8px` — floats above the block bounds.
- **Hover state:** Stripe opacity increases from 5% → 10%, subtle shadow appears (`0 2px 8px rgba(200, 155, 99, 0.12)`).
- **Content:** Identical structure to committed blocks — title, time range, effort category pill. Proposed blocks are not visually diminished in content, only in commitment state.

### Accept/Reject Controls (Sketch 009, Winner B)
- **Pattern:** Hover-reveal — controls invisible in idle state, appear on block hover.
- **Placement:** Vertically centered on the right side of the block (`position: absolute; top: 50%; right: 8px; transform: translateY(-50%)`).
- **Shape:** Circular 24px buttons, 1px border `border-default`, white background, subtle shadow.
- **Accept hover:** Green tint (`#dcfce7` background, `#22c55e` border, `#16a34a` text, `scale(1.1)`).
- **Reject hover:** Red tint (`#fef2f2` background, `accent-red` border/text, `scale(1.1)`).
- **Transition:** `opacity 0.15s` on the container, `all 0.15s` on individual buttons.

### Approval Animation
- **Accept:** Green ring flash keyframe (`box-shadow: 0 0 0 4px rgba(34, 197, 94, 0.2)` → settled). Block transitions to committed style (solid background, `accent-gold-pale` border). "AI" badge becomes green "✓".
- **Reject:** Fade-out + slight right-shift + scale down (`opacity: 0; transform: scale(0.95) translateX(10px)`) over 300ms.

### Bulk Approve Bar
- **Position:** Sticky at top of grid scroll area, z-index 10.
- **Style:** Gold-tinted gradient background (`rgba(200, 155, 99, 0.08)` → `0.03`), `accent-gold-pale` border, `backdrop-filter: blur(8px)`.
- **Content:** Left: text "Jarvis proposes **N blocks** for today". Right: counter pill ("0/4 accepted") + "Reject All" outline button + "Approve All" gold button.
- **"Approve All" button:** `accent-gold` background, white text, medium weight, radius-md. Hover: darker gold + stronger shadow.
- **Disappears:** After all blocks are resolved (approved or rejected), fades out over 300ms.

### Feedback Modal (on reject)
- **Trigger:** Appears when user rejects a block.
- **Style:** Centered modal with backdrop (`rgba(45, 42, 38, 0.3)`). Card is 320px wide, radius-lg, shadow-lg.
- **Content:** Title "Why did you reject this?", subtitle "Optional — helps Jarvis learn", textarea (60px height), Skip + Submit buttons.
- **Non-blocking:** Can be skipped entirely — the reject action completes regardless.

## CSS Patterns

```css
/* Proposed block */
.block-proposed {
  background: repeating-linear-gradient(
    -45deg,
    rgba(200, 155, 99, 0.05),
    rgba(200, 155, 99, 0.05) 4px,
    transparent 4px,
    transparent 8px
  );
  border: 1px solid var(--color-accent-gold-soft);
  border-left: 3px solid var(--color-accent-gold);
}
.block-proposed:hover {
  background: repeating-linear-gradient(
    -45deg,
    rgba(200, 155, 99, 0.10),
    rgba(200, 155, 99, 0.10) 4px,
    transparent 4px,
    transparent 8px
  );
  box-shadow: 0 2px 8px rgba(200, 155, 99, 0.12);
}

/* Floating AI badge */
.ai-badge {
  position: absolute;
  top: -8px;
  right: 8px;
  background: var(--color-accent-gold);
  color: #fff;
  font-size: 9px;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: var(--radius-full);
  letter-spacing: 0.04em;
  text-transform: uppercase;
  box-shadow: var(--shadow-sm);
}

/* Hover-reveal controls */
.hover-actions {
  position: absolute;
  top: 50%;
  right: 8px;
  transform: translateY(-50%);
  display: flex;
  gap: 4px;
  opacity: 0;
  transition: opacity 0.15s;
}
.block-proposed:hover .hover-actions { opacity: 1; }

/* Accept/reject icon buttons */
.icon-btn {
  width: 24px;
  height: 24px;
  border-radius: 9999px;
  border: 1px solid var(--color-border-default);
  background: var(--color-bg-card);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  font-size: 12px;
  transition: all 0.15s;
  box-shadow: var(--shadow-sm);
}
.icon-btn-accept:hover {
  background: #dcfce7;
  border-color: #22c55e;
  color: #16a34a;
  transform: scale(1.1);
}
.icon-btn-reject:hover {
  background: #fef2f2;
  border-color: var(--color-accent-red);
  color: var(--color-accent-red);
  transform: scale(1.1);
}

/* Approval animations */
@keyframes accept-flash {
  0% { box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.4); }
  50% { box-shadow: 0 0 0 4px rgba(34, 197, 94, 0.2); }
  100% { box-shadow: var(--shadow-sm); }
}
@keyframes reject-fade {
  0% { opacity: 1; transform: scale(1); }
  100% { opacity: 0; transform: scale(0.95) translateX(10px); }
}
```

## HTML Structures

```html
<!-- Proposed block on the grid -->
<div class="block block-proposed" style="top:...;height:...;">
  <div class="ai-badge">AI</div>
  <div class="hover-actions">
    <button class="icon-btn icon-btn-accept" title="Accept">✓</button>
    <button class="icon-btn icon-btn-reject" title="Reject">✕</button>
  </div>
  <div class="block-title">Deep work: API integration</div>
  <div class="block-time">10:00 – 12:00</div>
  <div class="block-effort">deep-work</div>
</div>

<!-- Bulk approve bar -->
<div class="bulk-bar">
  <span class="bulk-text"><strong>4 blocks</strong> proposed by Jarvis</span>
  <div class="bulk-actions">
    <span class="counter-pill">0/4 accepted</span>
    <button class="bulk-btn bulk-reject">Reject All</button>
    <button class="bulk-btn bulk-approve">Approve All</button>
  </div>
</div>
```

## What to Avoid

- **Dashed borders** — tested in Variant A (007), felt apologetic rather than confident. Stripes communicate "draft" better.
- **Always-visible action buttons** — tested in Variant A (009), cluttered the grid and made the AI feel like it was seeking permission.
- **Click-to-expand tray** — tested in Variant C (009), added an unnecessary extra click. For an autopilot, the default should be "this is fine" (no interaction needed), not "tell me what to do with this."
- **Pulsing/animating blocks** — tested in Variant C (007), the breathing animation was distracting at scale with 5+ blocks. Motion should be reserved for transitions, not resting state.

## Origin
Synthesized from sketches: 007, 009
Source files available in: sources/007-proposal-overlay/, sources/009-accept-reject-ui/
