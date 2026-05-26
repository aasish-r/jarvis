# Planner Onboarding / Empty State

## Design Decisions

### Setup steps with dismiss-all (Variant B v2 winner)
When the planner has no content (no GCal, no tasks scheduled, no guidelines), show a centered card overlaying a faded time grid:

- **Faded grid backdrop** (25% opacity) — orients the user about what the page will become
- **Numbered setup steps** — sequential presentation with active/pending/done states
- **Single dismiss footer** — "I'll set this up later — show me the planner" link at bottom
- **Not all steps mandatory** — user can dismiss the entire card without completing any step

### Steps
1. ✓ Create your account (always pre-completed)
2. Connect Google Calendar — "See your events as read-only blocks"
3. Schedule your first task — "Drag a task from the left rail onto a time slot"
4. Set up guidelines — "Define time budgets and rules"

### Step states
| State | Icon | Styling |
|-------|------|---------|
| Done | ✓ (white on gold circle) | Title struck through, muted |
| Active | Number (gold on chip bg, gold border) | Full description + CTA button visible |
| Pending | Number (disabled on chip bg) | Title only, no CTA |

### Dismiss behavior
- Footer link click → card gets `opacity: 0; transform: scale(0.96) translateY(-8px)` over 300ms → `display: none`
- Once dismissed, don't show again (persist in user settings)
- Completing all steps also triggers the same fade-out animation

### Rail empty states (shown alongside the setup card)
- **Left rail:** "No tasks yet. Add some tasks and they'll appear here for scheduling." + `+ Add a task` CTA
- **Right rail:** "Once you schedule tasks, Jarvis will explain why this plan makes sense."

### Why this won over alternatives
- **Checklist Card (A):** Per-item skip buttons added decision fatigue — user has to think about each one
- **Minimal Inline (C):** Too lightweight — new users need more guidance than just pill buttons
- **Per-item skip (v2-A):** Functional but noisy — the dismiss-all is simpler and non-mandatory steps don't need individual skip

## CSS Patterns

### Setup card
```css
.setup-card {
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-default);
  border-radius: var(--radius-lg);
  padding: 28px 32px;
  max-width: 400px; width: 100%;
  box-shadow: var(--shadow-md);
  position: relative; z-index: 1;
}
```

### Step icons
```css
.setup-icon { width: 28px; height: 28px; border-radius: 50%; display: flex; align-items: center; justify-content: center; }
.setup-icon.done { background: var(--color-accent-gold); color: white; }
.setup-icon.active { background: var(--color-bg-chip); color: var(--color-accent-gold); border: 1.5px solid var(--color-accent-gold-pale); }
.setup-icon.pending { background: var(--color-bg-chip); color: var(--color-text-disabled); }
```

### Dismiss animation
```css
.setup-card.dismissing {
  opacity: 0; transform: scale(0.96) translateY(-8px);
  transition: all 0.3s ease;
}
```

### Dismiss link
```css
.setup-dismiss {
  font-size: 11px; color: var(--color-text-dim);
  background: none; border: none; cursor: pointer;
  text-decoration: underline; text-decoration-color: var(--color-border-default);
}
```

## What to Avoid
- **Per-item skip buttons** — decision fatigue for a setup flow that's optional anyway
- **No grid backdrop** — the card looks orphaned without context of what it replaces
- **Blocking onboarding** — none of these steps should prevent using the planner. Dismiss = show empty grid immediately.
- **Showing setup card to returning users** — once dismissed or all steps completed, never show again

## Origin
Synthesized from sketches: 006 (v1 → v2)
Source files available in: sources/006-empty-state/
