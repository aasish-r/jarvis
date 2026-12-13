# Look A kit: "Warm paper, sharper"

Start from A-SHELL.dc.html (copy it, replace `<!-- PAGE CONTENT -->` inside `<main>`, keep the helmet CSS and the shell logic; add your own state to renderVals). Source of truth: project/look-A-Tokens.dc.html. Use only the values below. Copy is literal markup.

## Tokens
| Token | Hex | Use |
|---|---|---|
| ground | #f7f4ee | page, top bar |
| rail | #f1ece2 | Conversation rail |
| hover tint | #efe9dd | row hover/selected |
| chip tint | #ece3d2 | chips, running chip |
| ink | #1f1c18 | text, primary button, done strike, filled check |
| secondary | #4a443b | supporting text, nav |
| muted | #62594d | meta, labels, secondary-button border, skipped |
| umber | #8a5a1f | the one accent: links, ghost buttons, timers, focus ring, chart line (hover link #5e3c1b) |
| gold | #c89b63 | FILL only: running dot, chart fill (at .25 opacity), never text |
| red | #a8452c | delete text only |
| non-text grey | #8c8270 | empty circles, page dots, axis lines |
| hairline | #ddd5c6 | the single rule between groups |
| menu surface | #fdfbf7 + 1px #cfc6b6 + shadow `0 8px 24px rgba(31,28,24,.14)` | menus, dialogs, toasts only |
Radius: 4 inputs, 8 buttons/menus, 14-28 pill chips. Space: 4 8 12 16 24 32 48. Groups separated by 24-32px space, at most one hairline. No white cards, no gradients, no emoji, no letter-spacing, no uppercase.
Focus ring is global (helmet): `outline:2px solid #8a5a1f; outline-offset:2px`. Content padding in main: `28px 40px 24px`. Rows 56px tall, controls 44px.

## Type roles
- Page title (Fraunces only): `margin:0; font-family:Fraunces,Georgia,serif; font-weight:400; font-size:36px; line-height:1.15; letter-spacing:-0.01em`
- Journal entry text (Fraunces only): `font-family:Fraunces,Georgia,serif; font-size:18px; line-height:1.65`
- Figure: `font-size:32px; font-weight:500; line-height:1.2`
- Section heading: `margin:0 0 12px; font-size:20px; font-weight:600; line-height:1.3`
- Row title: `font-size:16px; font-weight:500`
- Body: `font-size:15px; line-height:1.5` (inherited from root)
- Secondary: `font-size:15px; color:#4a443b`
- Label (widget/field label, sentence case): `font-size:13px; font-weight:600; color:#62594d`
- Small/meta: `font-size:13px; color:#62594d` (12px is the floor, rare)

## Buttons (min-height 44)
Primary: `<button style="min-height:44px; padding:0 18px; border-radius:8px; border:none; background:#1f1c18; color:#f7f4ee; font-size:14px; font-weight:500">Add task</button>`
Secondary: `<button style="min-height:44px; padding:0 18px; border-radius:8px; border:1px solid #62594d; background:transparent; color:#1f1c18; font-size:14px">Leave it</button>`
Ghost: `<button style="min-height:44px; padding:0 12px; border:none; background:none; color:#8a5a1f; font-size:14px; font-weight:500">Discuss</button>`
Delete (text only): same as ghost with `color:#a8452c`. Never confirm; use a toast with Undo.
Icon button: `<button aria-label="Notifications" style="width:44px; height:44px; border:none; background:none; color:#4a443b"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 17V11a6 6 0 0112 0v6l1.5 2h-15z"/><path d="M10 21h4"/></svg></button>`
More (three dots): same button, svg `<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>`

## Chip
Neutral: `<span style="padding:4px 12px; border-radius:14px; background:#ece3d2; font-size:13px">Work</span>`
Accent: `<span style="padding:4px 12px; border-radius:14px; border:1px solid #8a5a1f; color:#8a5a1f; font-size:13px; font-weight:500">Repeats daily</span>`
Skipped: `<span style="padding:4px 12px; border-radius:14px; border:1px dashed #62594d; color:#4a443b; font-size:13px">Skipped</span>`

## Text input (always with a label)
`<label for="f1" style="display:block; font-size:13px; font-weight:600; color:#62594d">Task</label><input id="f1" placeholder="Add or pull in a task…" style="width:100%; box-sizing:border-box; min-height:44px; border:none; border-bottom:1px solid #62594d; background:transparent; font:inherit; color:#1f1c18">`
Filled-in values use ink; placeholders are fine at browser default.

## Segmented control
`<div role="group" aria-label="Period" style="display:inline-flex; border:1px solid #62594d; border-radius:8px; overflow:hidden"><button aria-pressed="true" style="min-height:44px; padding:0 20px; border:none; background:#1f1c18; color:#f7f4ee; font-size:14px; font-weight:500">Day</button><button aria-pressed="false" style="min-height:44px; padding:0 20px; border:none; border-left:1px solid #62594d; background:transparent; color:#1f1c18; font-size:14px">Week</button><button aria-pressed="false" style="min-height:44px; padding:0 20px; border:none; border-left:1px solid #62594d; background:transparent; color:#1f1c18; font-size:14px">Month</button></div>`

## Date stepper
`<div style="display:inline-flex; align-items:center"><button aria-label="Previous day" style="width:44px; height:44px; border:none; background:none; color:#4a443b"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg></button><span style="min-width:170px; text-align:center; font-size:16px; font-weight:500">Sunday, 13 December</span><button aria-label="Next day" style="width:44px; height:44px; border:none; background:none; color:#4a443b"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></button></div>`

## List rows
Rows live in `<ul style="list-style:none; margin:0; padding:0">`. Row shell (open): 
`<li class="row" style="display:flex; align-items:center; gap:4px; min-height:56px; border-radius:8px"> CHECK  BODY  CONTROLS </li>`
(`.row` hover/focus-within CSS is in the shell helmet; it tints #efe9dd and reveals `.ctl`.)

Check button wrapper (all states): `<button aria-label="Complete Talk about maid" style="width:44px; height:44px; flex:none; border:none; background:none; display:flex; align-items:center; justify-content:center; padding:0">CIRCLE</button>`
- open circle: `<span style="width:24px; height:24px; border-radius:50%; box-sizing:border-box; border:1.5px solid #1f1c18"></span>`
- done circle: `<span style="width:24px; height:24px; border-radius:50%; background:#1f1c18; display:flex; align-items:center; justify-content:center"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#f7f4ee" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>`  (aria-label "Mark Plan Kerala trip not done")
- skipped circle: `border:1.5px dashed #62594d`
- hover/focus circle: `border:1.5px solid #8a5a1f; box-shadow:0 0 0 4px #e5d6bc`

Body, open: `<div style="flex:1; min-width:0; padding:6px 0"><span style="font-size:16px; font-weight:500">Talk about maid</span><div style="font-size:13px; color:#62594d">Personal</div></div>`
Body, done (ink strike, title colour secondary, meta "Personal · done 11:40"):
`<div style="flex:1; min-width:0; padding:6px 0"><span style="position:relative; display:inline-block; max-width:100%"><span style="font-size:16px; font-weight:500; color:#4a443b">Plan Kerala trip</span><svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true" style="position:absolute; left:-3px; top:50%; width:calc(100% + 6px); height:10px; transform:translateY(-50%); overflow:visible"><path d="M0 6 C 14 2, 28 8, 46 4 S 82 3, 100 5" fill="none" stroke="#1f1c18" stroke-width="1.8" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg></span><div style="font-size:13px; color:#62594d">Personal · done 11:40</div></div>`
Body, skipped: same as done but title `color:#62594d`, path `stroke="#62594d" stroke-width="1.3" stroke-dasharray="4 4"`, meta "Personal · Skipped" (the word Skipped must appear), skipped circle.
Body, started: open circle, title as open, meta `Personal · <span style="color:#8a5a1f; font-weight:600">Started</span>` (no clock; "started 18 min ago" only if the page needs it). Row is not struck.
Controls (visible on hover/focus, always in DOM; at rest `opacity:0`): `<div class="ctl" style="display:flex; align-items:center; opacity:0"><button style="min-height:44px; padding:0 12px; border:none; background:none; color:#8a5a1f; font-size:14px; font-weight:500">Skip</button><button aria-label="More for Talk about maid" style="width:44px; height:44px; border:none; background:none; color:#4a443b">DOTS-SVG</button></div>`
For the "hover shown" illustration set `opacity:1` and `background:#efe9dd` on the li. Work tasks may add right-aligned meta `<span style="font-size:13px; color:#4a443b; padding-right:12px">2h · carried 1 day</span>`. Repeats: meta "Repeats daily".

## Widget block (no card)
`<section aria-labelledby="w1" style="border-top:1px solid #ddd5c6; padding-top:12px"><h3 id="w1" style="margin:0 0 6px; font-size:13px; font-weight:600; color:#62594d">Next on the calendar</h3><p style="margin:0; font-weight:500">Call home</p><p style="margin:2px 0 0; color:#4a443b">19:30–20:00</p></section>`
Use the hairline on at most the top of each widget; stack widgets with 24-32px gap. Never bg or border all round.

## Running chip (page body; the top bar has its own in the shell)
`<div style="display:inline-flex; align-items:center; flex-wrap:wrap; gap:6px 12px; padding:6px 6px 6px 14px; border-radius:26px; background:#ece3d2"><span style="width:8px; height:8px; border-radius:50%; background:#c89b63"></span><span style="font-size:14px"><span style="color:#62594d">Focus session</span> · <strong style="font-weight:600">Jarvis UX revamp</strong> · <span style="color:#8a5a1f; font-weight:600">42:00</span></span><button style="min-height:44px; padding:0 18px; border-radius:22px; border:1px solid #8a5a1f; background:transparent; color:#8a5a1f; font-size:14px; font-weight:500">Finish</button></div>`

## Toast with Undo (role=status, bottom-left of main, only menu-surface treatment)
`<div role="status" style="display:inline-flex; align-items:center; gap:8px; padding:0 8px 0 16px; min-height:48px; background:#1f1c18; color:#f7f4ee; border-radius:8px; box-shadow:0 8px 24px rgba(31,28,24,.14); font-size:14px">Moved Talk about maid to Monday<button style="min-height:44px; padding:0 12px; border:none; background:none; color:#e5d6bc; font-size:14px; font-weight:600">Undo</button></div>`
(#e5d6bc on ink is 11:1.)

## Popover menu
`<div role="menu" aria-label="More for Talk about maid" style="min-width:200px; padding:6px; background:#fdfbf7; border:1px solid #cfc6b6; border-radius:8px; box-shadow:0 8px 24px rgba(31,28,24,.14)"><button class="mi" role="menuitem" style="display:block; width:100%; min-height:44px; padding:0 12px; border:none; border-radius:6px; background:none; text-align:left; color:#1f1c18; font-size:14px">Move to tomorrow</button><button class="mi" role="menuitem" style="...same...">Edit</button><div role="separator" style="height:1px; margin:4px 6px; background:#ddd5c6"></div><button class="mi" role="menuitem" style="...same...; color:#a8452c">Delete</button></div>`
Position with a `position:relative` wrapper and `position:absolute; right:0; top:46px; z-index:10`.

## Journal note
Done (quiet, one line):
`<div style="display:flex; gap:12px; padding:12px 0"><span style="flex:none; width:22px; height:22px; margin-top:1px; border-radius:50%; border:1px solid #8c8270; color:#4a443b; font-size:12px; font-weight:600; display:flex; align-items:center; justify-content:center">1</span><div><p style="margin:0; font-weight:500">Task: Complete Jarvis UX revamp</p><div style="display:flex; align-items:center; gap:2px"><button style="min-height:44px; padding:0 12px 0 0; border:none; background:none; color:#4a443b; font-size:14px">Undo</button><button style="min-height:44px; padding:0 8px; border:none; background:none; color:#8a5a1f; font-size:14px; font-weight:500">Discuss</button></div></div></div>`
Needs your OK (umber number ring, label, three actions; hairline on top):
`<div style="display:flex; gap:12px; padding:12px 0 8px; border-top:1px solid #ddd5c6"><span style="flex:none; width:22px; height:22px; margin-top:1px; border-radius:50%; border:1px solid #8a5a1f; color:#8a5a1f; font-size:12px; font-weight:600; display:flex; align-items:center; justify-content:center">2</span><div><p style="margin:0; font-weight:500">Add 'Plan Kerala trip' for today (Sun, Dec 13)?</p><p style="margin:2px 0 0; font-size:13px; color:#8a5a1f; font-weight:600">Needs your OK</p><div style="display:flex; flex-wrap:wrap; align-items:center; gap:4px 6px; margin-top:6px"><button PRIMARY>Add task</button><button SECONDARY>Leave it</button><button GHOST>Discuss</button></div></div></div>`

## Chart frame (line + gold fill; figure above, no box)
`<figure style="margin:0"><figcaption style="font-size:13px; font-weight:600; color:#62594d; margin-bottom:6px">Weight, last 4 weeks</figcaption><svg viewBox="0 0 400 160" width="100%" role="img" aria-label="Weight fell from 73.0 to 72.4 kg over 4 weeks" style="display:block; max-width:520px"><path d="M40 20H390M40 70H390M40 120H390" stroke="#ddd5c6" stroke-width="1"/><path d="M40 120V140H390" fill="none" stroke="#8c8270" stroke-width="1"/><path d="M40 30 C120 40,200 70,260 85 S350 105,390 110 V140 H40Z" fill="#c89b63" fill-opacity=".25"/><path d="M40 30 C120 40,200 70,260 85 S350 105,390 110" fill="none" stroke="#8a5a1f" stroke-width="2.5" stroke-linecap="round"/><circle cx="390" cy="110" r="4" fill="#8a5a1f"/><g font-family="Inter,sans-serif" font-size="12" fill="#62594d"><text x="34" y="24" text-anchor="end">73</text><text x="34" y="74" text-anchor="end">72</text><text x="34" y="124" text-anchor="end">71</text><text x="40" y="156">15 Nov</text><text x="390" y="156" text-anchor="end">13 Dec</text></g></svg></figure>`
Axis labels 12px #62594d; one line, one fill; target line (if any) dashed `#62594d`. No legends boxes, no gridline darker than #ddd5c6; always give an aria-label summary and the key number as text nearby.

## Reminders
Done = ink hand strike. Skipped = dashed lighter strike + the word Skipped. Red only for Delete text. Gold never as text. Show each fact once. Glossary words. Undo instead of confirm. Nav: Today, Reflect ▾, Health, Planner ▾, Money (no gear, no Jarvis toggle); Settings and Log out live in the "Aasish ▾" menu.
