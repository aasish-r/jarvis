# AI Generation Flow

## Design Decisions

### "Plan my day" CTA (Sketch 008, Winner A)
- **Placement:** Top of the reasoning rail, full width, above all other rail content. This makes it the most prominent action on the planner page.
- **Style:** Gold button (`accent-gold` background, white text, `font-size: 13px; font-weight: 500`). Includes "✦" sparkle prefix.
- **Shadow:** `0 2px 8px rgba(200, 155, 99, 0.25)` — subtle glow that draws attention.
- **Hover:** Darker gold (`#b8894f`) + stronger shadow + `translateY(-1px)` lift.
- **Active:** `translateY(0)` + reduced shadow — tactile press feedback.

### Loading State
- **Type:** Centered overlay card on the time grid.
- **Overlay:** `rgba(250, 247, 242, 0.6)` (page-color at 60% opacity) + `backdrop-filter: blur(2px)`.
- **Card:** White background, `border-default`, `radius-lg`, `shadow-lg`, centered with `align-items: center; justify-content: center`.
- **Content:** Gold-bordered spinner (32px, 3px border, `spin 0.8s linear infinite`) + "Planning your day..." text (13px, medium weight) + "Analyzing tasks, calendar, and guidelines" subtitle (11px, muted).
- **Button state during load:** Inner spinner (14px) replaces text, opacity 0.7, pointer-events disabled.

### Post-Generation State
- **CTA transforms:** From gold filled "✦ Plan my day" → outline "↻ Replan" (`transparent` background, `accent-gold` text, `accent-gold-pale` border).
- **Hover on replan:** Subtle gold background tint (`rgba(200, 155, 99, 0.08)`) + stronger border.
- **Semantics:** The downgrade from primary to secondary communicates "I did my job; use me again if needed."
- **Loading overlay disappears** when proposal renders — no intermediate state.

## CSS Patterns

```css
/* Primary "Plan my day" button */
.plan-btn-gold {
  width: 100%;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  font-size: 13px;
  font-weight: 500;
  background: var(--color-accent-gold);
  color: #fff;
  border: none;
  box-shadow: 0 2px 8px rgba(200, 155, 99, 0.25);
  transition: all 0.2s ease;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}
.plan-btn-gold:hover {
  background: #b8894f;
  box-shadow: 0 4px 12px rgba(200, 155, 99, 0.35);
  transform: translateY(-1px);
}

/* Post-generation "Replan" button */
.plan-btn-replan {
  width: 100%;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  font-size: 13px;
  font-weight: 500;
  background: transparent;
  color: var(--color-accent-gold);
  border: 1px solid var(--color-accent-gold-pale);
  transition: all 0.2s ease;
}
.plan-btn-replan:hover {
  background: rgba(200, 155, 99, 0.08);
  border-color: var(--color-accent-gold);
}

/* Loading overlay */
.loading-overlay {
  position: absolute;
  inset: 0;
  background: rgba(250, 247, 242, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 15;
  backdrop-filter: blur(2px);
}
.loading-card {
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-default);
  border-radius: var(--radius-lg);
  padding: 24px 32px;
  text-align: center;
  box-shadow: var(--shadow-lg);
}
.loading-spinner {
  width: 32px;
  height: 32px;
  border: 3px solid var(--color-border-subtle);
  border-top-color: var(--color-accent-gold);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  margin: 0 auto 12px;
}
@keyframes spin { to { transform: rotate(360deg); } }
```

## HTML Structures

```html
<!-- CTA at top of reasoning rail -->
<div class="rail-cta">
  <button class="plan-btn plan-btn-gold">
    <span>✦</span> Plan my day
  </button>
</div>

<!-- Loading overlay on the time grid -->
<div class="loading-overlay">
  <div class="loading-card">
    <div class="loading-spinner"></div>
    <div class="loading-text">Planning your day...</div>
    <div class="loading-subtext">Analyzing tasks, calendar, and guidelines</div>
  </div>
</div>
```

## What to Avoid

- **Header-inline compact CTA** — tested in Variant B (008), felt like a secondary action. The AI planner is the primary value proposition; it deserves primary visual weight.
- **Button-only spinner** — tested in Variant C (008), too subtle. Users need to know something significant is happening (LLM call), not just that a button is loading.
- **Shimmer skeleton blocks** — tested in Variant B (008), hinted at the result shape which can set wrong expectations if the LLM returns a different number of blocks.

## Origin
Synthesized from sketch: 008
Source files available in: sources/008-plan-my-day-flow/
