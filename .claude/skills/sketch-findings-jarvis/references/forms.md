# Create / Edit Modal

## Design Decisions

### Phase 7 (ships now): split-grid form (Variant C)

640px-wide modal centered with a darkened backdrop. Modal opens **kind-locked** per CONTEXT.md D-11 — `+ Add a budget` opens to ⏱ Time budget mode; `+ Add a rule` opens to ⛔ Rule mode. Kind tabs at the top show both kinds but the non-current kind is disabled.

Inside the modal is a `split-form` with two columns:
- **Left (200px)**: field-list — three labels marking the conceptual sections (`⏱ What`, `📅 When`, `⚖ Strictness`). The active section gets `accent-gold` text; others are `text-muted`. This isn't a navigator — it's an at-a-glance map.
- **Right**: stacked field rows in three groups corresponding to the three field-list labels.

Footer is a thin top-bordered row with `Cancel` (left) and `Save` primary button (right).

### dow input (D-13)

Above the chip row, three shortcut buttons (`Every day` / `Weekdays` / `Weekends`) that snap the chips to the corresponding mask. Below, seven 32px circular tappable buttons in `MTWTFSS` order. Active days are `accent-gold`-filled; inactive are white with `border-default`.

### Hard toggle

A boxed switch row at the bottom of the form: title `"Make this a hard rule"`, helper text `"AI plans that violate it will be rejected (vs warned)"`, and an iOS-style switch on the right that turns `accent-red` when on. Picked red rather than gold because hard mode is the stricter mode — accent-red is Jarvis's destructive/warning color and matches the card-level hard pill.

### Field set per kind

- **Time budget:** category select (`deep_work | errand | admin | creative | social | exercise`), period kind-tabs (Daily / Weekly), target number input + unit suffix label, dow input, hard toggle
- **Rule:** rule-type kind-tabs (No meetings before / No meetings after / Protect block), time input(s) — single time for "before" or "after", a pair for "protect block" — with adaptive helper text below, dow input, hard toggle

### Future target (backlogged): AI prompt as default mode

Sketch 003-D adds a textarea + suggestion-pill prompt at the top of the modal. Submit transitions to an extracted-preview list with confirm/edit/discard rows. "Add manually instead" disclosure collapses the prompt and reveals the C split-grid for explicit field entry. Edit mode for existing guidelines always opens the C split-grid (kind locked at open time per D-11).

## CSS Patterns

### Modal frame
```css
.modal-backdrop {
  position: fixed; inset: 0;
  background: rgba(45, 42, 38, 0.35);
  display: flex; justify-content: center;
  padding-top: 12vh;
}
.modal {
  width: min(640px, 92vw);
  background: var(--color-bg-card);
  border: 1px solid var(--color-border-default);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  padding: 24px;
}
.modal-form { display: flex; flex-direction: column; gap: 20px; }
.modal-header h2 {
  font-family: var(--font-serif);
  font-size: 18px; font-weight: 400;
}
.modal-footer {
  display: flex; gap: 8px; justify-content: space-between; align-items: center;
  padding-top: 16px; border-top: 1px solid var(--color-border-subtle);
}
```

### Split form
```css
.split-form {
  display: grid; grid-template-columns: 200px 1fr; gap: 24px;
  border: 1px solid var(--color-border-subtle); border-radius: var(--radius-md);
  padding: 16px;
}
.split-form .field-list {
  border-right: 1px solid var(--color-border-subtle);
  padding-right: 16px;
}
.split-form .field-list ul {
  list-style: none; margin: 0; padding: 0;
  font-size: 12px; color: var(--color-text-muted);
}
.split-form .field-list ul li.active {
  color: var(--color-accent-gold); font-weight: 500;
}
```

### Kind tabs (also used for period)
```css
.kind-tabs {
  display: inline-flex; gap: 4px; padding: 4px;
  background: var(--color-bg-chip); border-radius: var(--radius-full);
}
.kind-tabs button {
  background: transparent; border: 0;
  padding: 6px 14px; border-radius: var(--radius-full);
  font-size: 12px; color: var(--color-text-muted);
}
.kind-tabs button.active {
  background: var(--color-bg-card);
  color: var(--color-text-primary);
  box-shadow: var(--shadow-sm);
}
```

### dow input (32px chips)
```css
.dow-input { display: flex; gap: 4px; }
.dow-input button {
  width: 32px; height: 32px;
  border-radius: var(--radius-full);
  border: 1px solid var(--color-border-default);
  background: var(--color-bg-card);
  font-size: 12px; font-weight: 500;
}
.dow-input button.on {
  background: var(--color-accent-gold);
  color: var(--color-text-oncard-dark);
  border-color: var(--color-accent-gold);
}

.dow-shortcuts { display: flex; gap: 4px; margin-bottom: 8px; }
.dow-shortcuts button {
  background: transparent; border: 1px solid var(--color-border-default);
  border-radius: var(--radius-full);
  padding: 4px 10px; font-size: 11px; color: var(--color-text-muted);
}
```

### Hard-toggle switch
```css
.hard-toggle {
  display: flex; align-items: center; justify-content: space-between;
  padding: 12px 14px;
  background: var(--color-bg-edit);
  border: 1px solid var(--color-border-default);
  border-radius: var(--radius-md);
}
.switch {
  position: relative; width: 36px; height: 20px;
  background: var(--color-border-default);
  border-radius: var(--radius-full);
  cursor: pointer; transition: background 0.15s ease;
}
.switch::after {
  content: ''; position: absolute; top: 2px; left: 2px;
  width: 16px; height: 16px;
  background: var(--color-bg-card); border-radius: 50%;
  transition: transform 0.15s ease;
  box-shadow: var(--shadow-sm);
}
.switch.on { background: var(--color-accent-red); }
.switch.on::after { transform: translateX(16px); }
```

## HTML Structure (time budget mode)

```html
<div class="modal-backdrop">
  <div class="modal">
    <div class="modal-form">
      <header class="modal-header">
        <h2>New time budget</h2>
        <button class="close">×</button>
      </header>

      <div class="kind-tabs">
        <button class="active">⏱ Time budget</button>
        <button disabled>⛔ Rule</button>
      </div>

      <div class="split-form">
        <aside class="field-list">
          <ul>
            <li class="active">⏱ What</li>
            <li>📅 When</li>
            <li>⚖ Strictness</li>
          </ul>
        </aside>
        <div class="modal-form">
          <div class="row-2">
            <div class="row">
              <label class="label">Category</label>
              <select class="select">…</select>
            </div>
            <div class="row">
              <label class="label">Period</label>
              <div class="kind-tabs">
                <button class="active">Daily</button><button>Weekly</button>
              </div>
            </div>
          </div>
          <div class="row">
            <label class="label">Target</label>
            <div style="display:flex;gap:8px;align-items:center;">
              <input type="number" class="input" />
              <span>hours per day</span>
            </div>
          </div>
          <div class="row">
            <label class="label">Days this applies</label>
            <div class="dow-shortcuts">
              <button>Every day</button><button>Weekdays</button><button>Weekends</button>
            </div>
            <div class="dow-input">
              <button class="on">M</button>…<button>S</button>
            </div>
          </div>
          <div class="hard-toggle">
            <div>
              <h4>Make this a hard rule</h4>
              <p>AI plans that violate it will be rejected (vs warned)</p>
            </div>
            <div class="switch"></div>
          </div>
        </div>
      </div>

      <footer class="modal-footer">
        <button class="btn">Cancel</button>
        <button class="btn btn-primary">Save</button>
      </footer>
    </div>
  </div>
</div>
```

## What to Avoid

- **Variant A (flat form):** Lost visual hierarchy — every field looked equally important. Worked for time budget but felt cramped for rule.
- **Variant B (progressive disclosure):** The two-step flow added a click for no real gain at this form length. Useful if the form grew past 8+ fields; current form has 5–6.

## Origin

Synthesized from sketch: 003-guideline-modal
Source: `sources/003-guideline-modal/`
