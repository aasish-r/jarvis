---
quick_id: 260526-dmn
type: execute
mode: quick
autonomous: true
files_modified:
  - frontend/src/components/GuidelineModal.tsx
  - frontend/src/__tests__/Guidelines.test.tsx
must_haves:
  truths:
    - "When user clicks 'Add guideline' with an empty cutoff time on a Rule, a red error banner appears above the footer."
    - "The invalid time input visibly shows a red border (border-accent-red) instead of border-border-default."
    - "Per-field error text remains visible alongside the new banner (banner does not replace it)."
    - "After fixing the field and saving again, the banner disappears, the red border clears, and onSave is called once with the correct payload."
    - "Validation logic is unchanged — only how invalidity is presented changes."
  artifacts:
    - path: "frontend/src/components/GuidelineModal.tsx"
      provides: "Red border on invalid time/target inputs + visible error banner near save button when errors are present after a save attempt."
    - path: "frontend/src/__tests__/Guidelines.test.tsx"
      provides: "Test cases asserting banner presence, red-border class on the cutoff input, modal stays open, onSave NOT called on invalid; banner/border clear after fix."
  key_links:
    - from: "GuidelineModal handleSave()"
      to: "errors state -> banner + input border classes"
      via: "Object.keys(errors).length gate for banner; per-field errors.time / errors.target gate for input border helper."
      pattern: "border-accent-red"
---

<objective>
Make GuidelineModal validation failures unmistakable. Today, when a user clicks "Add guideline" on a Rule without filling the cutoff time, the form silently rejects the save — only a small `text-[12px] text-accent-red` line appears under the input. The "Add guideline" button looks dead.

This plan adds two visual signals on top of the existing per-field error text:
1. A red border on the offending time/target inputs (`border-accent-red` replaces `border-border-default`, including the focus state).
2. A short error banner ("Couldn't save — fix the highlighted fields.") rendered above the footer whenever `errors` is non-empty.

The validation logic itself does NOT change. No default values are introduced. Per-field error text remains.

Purpose: User reported this exact flow is invisible — they thought the button was broken. The user explicitly chose "Louder validation" over "Sensible defaults".

Output:
- Updated `frontend/src/components/GuidelineModal.tsx` with conditional red border on time/target inputs + a banner block above the footer.
- Extended `frontend/src/__tests__/Guidelines.test.tsx` with test cases covering: invalid save shows banner + red border + modal stays open + onSave not called; subsequent fix clears banner + border + onSave called once with correct payload.
</objective>

<execution_context>
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/workflows/execute-plan.md
</execution_context>

<context>
@CLAUDE.md
@frontend/CLAUDE.md
@frontend/src/components/GuidelineModal.tsx
@frontend/src/__tests__/Guidelines.test.tsx

<interfaces>
<!-- Existing tokens already used in GuidelineModal.tsx (no new tokens needed):
     - text-accent-red               (per-field error text color, lines 382, 441, 474, 533, 552)
     - border-border-default         (default input border)
     - focus:border-border-focus     (default focused border)
     - border-border-subtle          (footer top border)
     - bg-bg-card / bg-bg-page / bg-bg-edit / bg-bg-chip
     The Tailwind config supports `accent-red` opacity utilities (e.g.
     `bg-accent-red/10`, `border-accent-red/30`) — these are standard Tailwind
     opacity modifiers on the existing `accent-red` color token.

     Existing input className strings to modify:
     - #gm-target  (line 373): "border border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus w-24"
     - #gm-end-time (line 430): "border border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus"
     - #gm-start-time (line 464): same shape as gm-end-time
     - #gm-pb-start (line 503): same shape
     - #gm-pb-end (line 521): same shape

     errors record fields used in this component:
     - errors.time   — gates time-input red border (no_meetings_before, no_meetings_after, protect_block — all four time inputs share this single error key)
     - errors.target — gates target-input red border
     - errors.dow    — already shown via per-field text; out of scope for border treatment (DowChipPicker is a button cluster, not an input)
-->
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add red-border helper + error banner to GuidelineModal</name>
  <files>frontend/src/components/GuidelineModal.tsx</files>
  <action>
Modify `GuidelineModalInner` in `frontend/src/components/GuidelineModal.tsx` to make validation failures visible. Do NOT change `validate()`, `defaultsForKind`, payload construction, or any other logic — this is a presentation-only change.

1. Inside the component (above the `return`), add a small helper function:

   - Name: `inputClass(hasError: boolean)`.
   - Returns the existing input className string with `border-border-default` swapped for `border-accent-red` and `focus:border-border-focus` swapped for `focus:border-accent-red` when `hasError` is `true`. When `hasError` is `false`, returns the existing default string.
   - Keep two variants because the target input has the extra `w-24` width class while the time inputs do not. Either return the shared prefix and let the call site append `w-24`, OR define two helpers (e.g. `timeInputClass(hasError)` and `targetInputClass(hasError)`). Pick whichever keeps the JSX readable; both are fine.
   - Tailwind requires static class strings — DO NOT build the class string with template-literal interpolation that hides the literal `border-accent-red` / `focus:border-accent-red` / `border-border-default` / `focus:border-border-focus` tokens from the JIT scanner. Branch with a ternary that returns one of two fully-literal strings.

2. Replace the className on each of the five inputs with the helper:
   - `#gm-target` (currently line 373): use the target variant with `errors.target` as the boolean.
   - `#gm-end-time` (currently line 430): use the time variant with `errors.time` as the boolean.
   - `#gm-start-time` (currently line 464): same — `errors.time`.
   - `#gm-pb-start` (currently line 503): same — `errors.time`.
   - `#gm-pb-end` (currently line 521): same — `errors.time`.

3. Add the error banner. Compute `const hasErrors = Object.keys(errors).length > 0;` near the existing `saveLabel` const (line 243). Render the banner between the form body `</div>` (closing the `space-y-5` block, currently line 587) and the footer `<div className="flex justify-end gap-2 mt-6 pt-3 border-t border-border-subtle">` (currently line 590), so the banner sits visually attached to the save button's region above the footer divider.

   Banner JSX shape:
   - Wrapper `div` with `role="alert"` for accessibility.
   - `className="bg-accent-red/10 text-accent-red border border-accent-red/30 rounded-md px-3 py-2 text-[12px] mt-4"`.
   - Text content: `Couldn't save — fix the highlighted fields.` (use a Unicode em dash; match the curly apostrophe in "Couldn't" — the codebase already uses non-ASCII typography in copy).
   - Render conditionally: `{hasErrors && (<div role="alert" className="...">Couldn't save — fix the highlighted fields.</div>)}`.

4. Do NOT remove or modify any existing per-field `<p className="text-[12px] text-accent-red mt-1">...</p>` blocks — they stay. The banner is additive.

5. Keep comments minimal. Do not add a "while I'm here" cleanup of the existing kind-tabs comment block. Do not refactor unrelated structure.

After editing: run `cd frontend && npm run lint -- src/components/GuidelineModal.tsx` (or whatever the project's lint scope command is — check package.json scripts) and run `cd frontend && npx tsc --noEmit` to confirm no type errors. Then proceed to Task 2.
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend &amp;&amp; npx tsc --noEmit</automated>
  </verify>
  <done>
- `GuidelineModal.tsx` compiles under strict TypeScript.
- The five inputs (`#gm-target`, `#gm-end-time`, `#gm-start-time`, `#gm-pb-start`, `#gm-pb-end`) use the new `inputClass`-style helper and render `border-accent-red` / `focus:border-accent-red` when their gating error key is set, and the original `border-border-default` / `focus:border-border-focus` when not.
- A `role="alert"` banner with text "Couldn't save — fix the highlighted fields." renders above the footer whenever `Object.keys(errors).length > 0`.
- Existing per-field error `<p>` elements are unchanged.
- `validate()`, `defaultsForKind`, `buildPayload`, `handleSave`, and the rest of the component logic are byte-for-byte unchanged except for the `hasErrors` derivation and the className substitutions.
  </done>
</task>

<task type="auto">
  <name>Task 2: Extend Guidelines.test.tsx with louder-validation assertions</name>
  <files>frontend/src/__tests__/Guidelines.test.tsx</files>
  <action>
APPEND new test cases to the existing `describe("GuidelineModal", ...)` block in `frontend/src/__tests__/Guidelines.test.tsx`. Do NOT rewrite, reorder, or remove existing tests. Place the new `it(...)` cases after the existing "validates no_meetings_before requires end_time" case and before the "validates dow_mask requires at least one day" case.

Add these test cases:

1. `it("shows error banner and red input border when Rule cutoff is empty", ...)`:
   - Render `<GuidelineModal open mode="create" kind="rule" onClose={vi.fn()} onSave={onSave} />` with `const onSave = vi.fn().mockResolvedValue(undefined);`.
   - Default rule type is `no_meetings_before` and `endTime` defaults to `""` — leave them.
   - Click `screen.getByRole("button", { name: /Add guideline/i })`.
   - Assert the banner is in the document: `expect(await screen.findByRole("alert")).toHaveTextContent(/Couldn't save/i)`. Use `findByRole` (await) so the assertion waits a microtask for `setErrors` to flush.
   - Assert the cutoff time input has the red border class. Locate it via `screen.getByLabelText(/Cutoff time/i)` and assert `expect(input.className).toContain("border-accent-red")`. (Tailwind classes are literal strings in the rendered DOM, so substring assertion is reliable.)
   - Assert the modal is still open: `expect(screen.getByRole("heading", { name: /New rule/i })).toBeInTheDocument()`.
   - Assert `expect(onSave).not.toHaveBeenCalled()`.

2. `it("clears banner and red border after fixing the cutoff time", ...)`:
   - Same render setup as above.
   - First click "Add guideline" with empty time to trigger the error state. `await screen.findByRole("alert")` to confirm the banner appeared.
   - Then `fireEvent.change(screen.getByLabelText(/Cutoff time/i), { target: { value: "09:00" } })`.
   - Click "Add guideline" a second time.
   - Wait for async: `await new Promise((r) => setTimeout(r, 0));` (mirrors the "submits valid time_budget payload" test pattern).
   - Assert the banner is gone: `expect(screen.queryByRole("alert")).not.toBeInTheDocument()`.
   - Assert the red border class is gone from the cutoff input: `expect(screen.getByLabelText(/Cutoff time/i).className).not.toContain("border-accent-red")` AND `expect(screen.getByLabelText(/Cutoff time/i).className).toContain("border-border-default")`.
   - Assert `expect(onSave).toHaveBeenCalledTimes(1)` and that the payload is `{ kind: "rule", params: { kind: "rule", type: "no_meetings_before", end_time: "09:00" }, is_hard: false, dow_mask: "MTWTFSS" }`.

3. (Optional, only if it adds <10 lines — skip if it would balloon the file): `it("shows red border on target input when time_budget target is 0", ...)`:
   - Render with `kind="time_budget"`.
   - Set target input value to `"0"`.
   - Click "Add guideline".
   - Assert banner appears: `await screen.findByRole("alert")`.
   - Assert the target input has `border-accent-red`: `expect(screen.getByLabelText(/Target$/i).className).toContain("border-accent-red")`.

Do NOT mock `useGuidelines` — the existing tests use the `onSave` prop directly via `vi.fn()`, which is the canonical pattern in this file. Follow that pattern exactly.

After editing: run `cd /Users/arampalli/code/misc/jarvis/frontend &amp;&amp; npx vitest run src/__tests__/Guidelines.test.tsx`.
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend &amp;&amp; npx vitest run src/__tests__/Guidelines.test.tsx</automated>
  </verify>
  <done>
- All existing tests in `Guidelines.test.tsx` still pass unchanged.
- The new "shows error banner and red input border when Rule cutoff is empty" test passes: banner appears, input has `border-accent-red`, modal stays open, onSave not called.
- The new "clears banner and red border after fixing the cutoff time" test passes: banner is removed, border returns to `border-border-default`, onSave called once with the correct payload, modal closes (onClose was called — but we don't assert that here since the existing tests also don't bother).
- Optional time_budget test passes if included.
- No test relies on private implementation details — only on observable DOM state (role, text, class names).
  </done>
</task>

</tasks>

<verification>
Manual smoke test (operator runs after both tasks complete):

1. `cd /Users/arampalli/code/misc/jarvis &amp;&amp; make dev` — wait for both backend (8000) and frontend (5173) to come up.
2. Open `http://localhost:5173/guidelines` in a browser, log in if needed.
3. Click "+ New guideline" → choose "Rule".
4. Without filling anything, click "Add guideline".
5. Confirm:
   - The cutoff time input has a red border.
   - A red banner ("Couldn't save — fix the highlighted fields.") appears just above the Cancel/Add guideline buttons.
   - The per-field "Set a time for this rule." text is still visible under the input.
   - The modal is still open.
6. Type a valid time (e.g., 09:00) and click "Add guideline" again.
7. Confirm: banner disappears, red border clears, modal closes, the new guideline appears in the list.
8. Optional: switch rule type to "Protect block", set start `11:00` and end `09:00`, save — confirm both inputs (or at least one) get the red border + banner.

Run the standard frontend lint:
```
cd /Users/arampalli/code/misc/jarvis &amp;&amp; make lint
```
Lint must pass before commit.
</verification>

<success_criteria>
- `frontend/src/components/GuidelineModal.tsx` renders red borders on invalid time/target inputs and an `role="alert"` banner above the footer when any error is present after a save attempt.
- Validation logic (`validate()` body, `defaultsForKind`, payload building) is unchanged.
- No new CSS files, no inline styles, no new Tailwind tokens — only existing tokens (`accent-red`, `border-default`, `border-focus`) and standard Tailwind opacity modifiers.
- `frontend/src/__tests__/Guidelines.test.tsx` passes with at least 2 new test cases covering the failure → banner+red-border state and the recovery state.
- `cd frontend && npx tsc --noEmit` passes.
- `cd frontend && npx vitest run src/__tests__/Guidelines.test.tsx` passes.
- `make lint` from project root passes.
</success_criteria>

<output>
Create `.planning/quick/260526-dmn-make-guidelinemodal-rule-cutoff-time-val/260526-dmn-SUMMARY.md` when done, summarizing:
- The exact className strings used (so future changes can grep for them).
- The banner's text and DOM role.
- Which test cases were added and what they assert.
- Confirmation that no validation logic was changed.
</output>
