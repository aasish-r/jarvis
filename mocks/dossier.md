# Jarvis UI/UX revamp — decision dossier (13 Dec 2026)




## Owner requests
TODAY: Today button always opens Today like Android home; cross items off in place (no Crossed-off column); remove This week and Someday; skip items without opening them; show running timers like Pixel's torch shortcut; multiple home screens with widgets the owner customises; swipe between pages like Android.
JOURNAL: month strip too big — rethink; Discuss on every suggestion (incl. needs-your-OK) so the owner can tell Jarvis in the rail what to do; no gaps between suggestions.
FOCUS: add a Day option; remove Best hours; remove the Today section in Week.
HEALTH: graphs are bad (weight, food log…); allow widgets to customise; issues can be marked done, deleted or archived.
TASKS: only the new design language. GOALS: progress notes stacked one below another look bad — limit or rethink. NOTES: lots of UI bugs — fix.
MONEY: select transactions and talk about them ("had a party yesterday evening" → those expenses marked automatically); select and say "this was for X" makes the change; make it much easier; Money has one page — remove its nav dropdown.
GENERIC: settings icon into the name menu with Log out; remove the Jarvis rail toggle from the nav bar, put collapse somewhere more intuitive; revamp the Android app completely — phone centres on chat with Jarvis + Today, not every web feature needs to be on phone, chat shows phone-friendly View Component cards; find bugs, poor design, redundancy, refactors, YAGNI.
CONSTRAINT: no changes to the app or design system until the owner has seen final mocks of all pages.
REPO RULE 'Powerful but simple': no new modes, screens, nouns or confirmations; map concepts onto existing primitives (Tasks, View Components, Panes, Panel Sets, Comments, Tags); if two affordances do the same job delete one; rank options by user impact, not build effort.


## Owner-confirmed decisions
- Look A 'Warm paper, sharper' (warm paper ground #f7f4ee, ink #1f1c18, single umber accent #8a5a1f for text, gold only as fill, Fraunces for titles + journal text, Inter elsewhere, 15px base, 12px floor, no uppercase micro-labels, no white cards on cream).
- Today: page 1 fills itself from data; more pages exist only by pinning a View Component (from a Pane's 'Pin to page' or by asking Jarvis); no widget gallery, no edit mode.
- Swipe between home pages like Android (trackpad/drag/arrow keys/dots; finger on phone).


## Recommended decisions drawn on the final mocks (NOT yet confirmed)


### Today
- Page 1 fills itself from the data, more pages made by pinning (owner)
- Swipe between pages like Android home screens (owner)
- Swipe is real: onPointerDown/Move/Up/Cancel on the page track in renderVals. Drag starts after 8px so row buttons still click. translateX follows the pointer, edges resist, release snaps to the nearest page. Arrow buttons and the Day, Body, Money dots (aria-current) also switch pages. Interactive. (recommended)
- Name menu (Settings, separator, Log out) is toggleable on Today. It is open by default on the TodayPin board. Shell is otherwise copied from A-SHELL unchanged (recommended)
- One list in sample order, no section headings. Done is struck in place (ink hand strike). Skipped is dimmed with the dashed strike, the word Skipped and a Restore button that is always visible. Fish tank clean shows Started with no clock. Talk about maid is drawn in hover state (umber ring, Skip, more) (recommended)
- Running strip and the quiet chip 'Jarvis is showing: Weight trend ›' sit above the list, in a row (recommended)
- Add line 'Add or find a task…' is drawn with the typeahead open: 'Plan Kerala trip · Backlog' with '↩ to add to today' (highlighted), then 'Create ‘Plan Ke’'. 'Backlog · 23' is a link on the same line, since it opens the existing drawer (recommended)
- Right column cards, with a hairline on top only: Next on the calendar (Call home 19:30–20:00), Bill due (Electricity ₹2,310, Tue 15 Dec), Habit (Meditate 1 of 3), Coach (one action 'Add the block' + Discuss) (recommended)
- Pages 2 and 3 hold pinned views with no card boxes. Body: Weight trend with a chart, 72.4 kg, down 0.6 kg in 4 weeks, target 70 kg; Food today 1,450 of 1,800 kcal with a bar. Money: Available ₹18,400 until salary on 1 Jan; Bills due. Each view has a drag handle and Unpin that appear on hover or focus (Weight trend is drawn with them shown) (recommended)
- TodayPin: the Conversation rail holds Jarvis's weight-trend Pane with 'Pin to page ▾' open (Day, Body ticked, Money, separator, New page). The Body page beside it shows the view arriving in a dashed slot marked 'Pinned just now', with a toast 'Pinned Weight trend to Body · Undo'. No confirmation, Undo instead. No caption (recommended)

Open questions:
- Electricity appears as a card on page 1 and again as Bills due on the Money page when pinned. Should a pinned Bills due view suppress the page-1 card, to show each fact once?
- Does a card that was pinned to a page disappear from page 1 as well, or are pins only copies?
- Does 'New page' create a fourth page with a name Jarvis picks (for example from the view's topic), or does the owner name it? The board shows only the menu item.
- The hover-only drag handle is not usable by keyboard for reordering. Is Unpin plus pinning to a chosen page enough, or do we need keyboard Move left and Move right in the handle's menu?
- Page names Day, Body, Money are fixed labels on the dots. The mock does not show how a New page is named or renamed.
- Not rendered or screenshot-checked here. I checked the files by reading only (tags closed, holes traced to renderVals), so a visual check of the typeahead overlay and the chart sizes is still needed.

### Journal
- Look A tokens, Fraunces only for the page title, the 'How was today?' heading and entry text (owner)
- Page 1 fills itself + pages by pinning; swipe between pages (owner) - not relevant to Journal, nothing drawn for it
- Global shell copied unchanged from A-SHELL (Reflect current, running chip, Aasish menu, collapsible rail) (recommended)
- Week strip Mon 7 - Sun 13 in one row, dots under 8, 9, 10, 12, 13, today selected as an ink circle, previous/next week arrows, Today jump (recommended)
- Month name 'December 2026 ▾' opens a small month popover with entry dots; drawn closed, toggles on click (recommended)
- Numbered markers 1-5 at the start of source lines; notes packed from the top with no gaps, numbered to match; hover on a line or a note highlights the other (recommended)
- Every note has Discuss: done shows Undo and Discuss; needs your OK shows 'Add task: <title>', 'Leave it' and Discuss (recommended)
- Conversation shows the note 2 Discuss settled: 'Add it for tomorrow morning instead' then 'Added Plan Kerala trip for Mon 14 Dec, 9:00 · Undo'; note 2 reads done 'Task: Plan Kerala trip · tomorrow 9:00' (recommended)
- One Reflections region under the entry with a single hairline, two columns (Your day, Your week), sample data only (recommended)
- Undo instead of confirmation; Add/Leave/Undo on notes work live and the 'need your OK' count updates (recommended)

Open questions:
- The brief's header text says '4 need your OK', but with note 2 already settled only 3 notes (3, 4, 5) still need it. The count is computed, so the board shows '3 need your OK' as drawn and goes to 4 if Undo is pressed on note 2. Should the header show 4 anyway?
- The 1-5 markers sit on source lines 1 and the four plan bullets, and the two original '---' and 'Release after this' lines are merged into one line. Is that merge OK?
- The Reflections wording for Your day and Your week uses only the shared sample data. Does the owner want Jarvis-written prose there instead?

### Focus
- Look A, Warm paper sharper, tokens only (owner)
- Page 1 fills itself + pages by pinning; swipe between pages (owner; not visible on Focus, no change to it)
- Shell copied from A-SHELL unchanged (nav, running chip, bell, Aasish menu, rail with collapse/expand); only the rail example exchange changed to a focus question; menu and rail toggles stay interactive (recommended)
- Day: segmented Day|Week|Month with Day pressed, stepper 'Sunday, 13 December', figures row without cards (Focused 2h 04m target 2h reached, 2 Blocks, 3 Opens during focus, 48 min Outside focus 'just measured', never 'distraction') (recommended)
- Day: 07:00-23:00 timeline in two lanes, Planned dashed outline vs Worked gold fill (shape cue, not colour only), umber 2px Now marker labelled 'Now 18:20', times stated once in the list below it, with a Running chip and Finish for 17:38- (recommended)
- Day: 3 pauses with the owner's answers verbatim, one coach line with Ask Jarvis (recommended)
- Week: kept everything in the current Week view except Best hours and the Today card: This week's change, Focused/Days on target/Opens/Blocks figures, Focused time a day chart with dashed 2h target, Opens during focus (opens and minutes a day), Outside focus per day, Why you opened them, Next to try, Target with Raise to 2h 15m, What works for you (recommended)
- Week: 'Distraction during focus' renamed 'Opens during focus' and 'Where your time went' to 'Outside focus' for neutral wording; Follow-through folded into the week-change section as one muted line; next-week arrow disabled (recommended)
- Charts use one gold fill and umber text/focus only, hairline only at top of groups, no cards, no letter-spaced caps; every chart has an aria-label with values (recommended)

Open questions:
- Week per-day opens (1,0,0,2,0,1,3) and minutes (3,0,0,6,0,2,8) are derived from the earlier mock and truncated source; Sunday 3 and the total of 7 opens/19 min need real data. 'You answered 3 of 7' replaces the old '3 of 10' to stay consistent with the chart.
- Check-in focus figure from the current Week view ('No last week to compare') was dropped as empty, and Follow-through is a muted line; confirm both can go or return as figures once there is data.
- Day pauses need a small per-day backend read (answers are stored per pause but no per-day read exists yet).
- Running state appears in both the top-bar chip and the Day timeline row with Finish, as the brief asked; confirm the duplicate Finish is acceptable.

### Health
- Page 1 fills itself and further pages come by pinning (owner): fixed cards (Weight, Food, Sleep, Steps & workouts, Conditions) fill the page; pinned View Components sit in a row above them
- Pinned View Components use the same Pin to page gesture as Today (recommended): the rail example offers a Pin to page button; each pinned widget has a hover/focus drag handle and an Unpin button (the first is shown in its hover state). Unpin shows an Undo toast
- Card menu reads Open large, Move to top, Hide (recommended): Move to top works and reorders the cards via CSS order. This follows the GLOSSARY.md Pin to top / Hide arrangement, with Pin to top renamed Move to top
- Honest charts (recommended): true aspect ratio (fixed viewBox, never stretched), date x-axis, y-axis labels with units, low/high/latest as text under each card, a labelled dashed target on Weight, Food and Sleep. Food and Sleep bars start at zero and unlogged days show as dashed stubs. Steps & workouts is a square-cell grid with weekday and month labels and a legend. Lower back pain severity is drawn on its own 0 to 10 axis
- Weight card (recommended): faint daily dots, 7-day average line, latest value labelled at the line end, and a hover or tap readout that works. Hovering or clicking a day moves a crosshair and updates the readout; arrow keys work on the focused chart. Food, Sleep and the grid use native SVG tooltips on hover
- Conditions (recommended): the section uses the GLOSSARY.md word Condition, not Health issue. It lists Lower back pain (Ongoing since 2 Dec), Seasonal cold (Getting better) and Vitamin D low (Managing). Each row menu offers Done (resolved, Reopen later), Archive (hidden from the page) and Delete (red text, Undo toast, no confirm). A quiet '2 done · 1 archived' line expands the shelf, where Reopen restores a row. All of this works
- Large chart (recommended): Weight with a 30 days / 90 days / 1 year segmented control, a legend, dashed Target 70 kg, 7-day average, dotted goal pace line, hover readout with a 'above/below goal pace' note, lowest/highest/latest/to-your-goal figures, and a 'Show the last 7 days as a table' disclosure. Back to Health and Close controls frame it as the expanded view of the card
- Shell kept identical to A-SHELL (recommended): Health is marked as the current page, the running chip is shown, and only the rail's example exchange is changed to fit the page

Open questions:
- Goal pace: no goal date exists in the sample data, so the dotted pace line assumes 0.2 kg a week from the start of the window and stops at 70 kg. Should the owner set a goal date, so the pace line becomes the pace needed to hit it?
- The two pinned widgets (Daily targets: Protein 1.2 g/kg, Fiber 25 g; Visit brief) are placeholders built from existing sample facts. Which View Components does the owner actually pin?
- Sample-only values: the 1y/90d weight history, Food, Sleep and activity series, and the back-pain severity series are generated sample data, not owner data. Only the shared sample figures are exact (72.4 kg, 1,450 kcal, 38 of 84 active days, 6h 40m, and so on).
- Done / Archived Condition names (Tension headache, Sprained ankle, Dry skin) are invented only to make '2 done · 1 archived' real.
- Hide in the card menu is drawn but does nothing. It exists in the Health card arrangement per GLOSSARY.md, so it is kept as is.
- Neither board was rendered, because no browser was available. Both were checked by a markup balance script plus running renderVals in node and calling a hover handler. A visual pass in the canvas is advised, especially for text collisions in the large chart's 90d and 1y views and the 12px target labels.

### Goals
- Page 1 fills itself, further pages by pinning (owner): not applicable to Goals, nothing drawn
- Shell copied from A-SHELL unchanged (Planner marked current, running chip kept, rail example exchange set to a goal note) (recommended)
- Goal list is a plain link list, selected goal tinted, no cards or hairline boxes; one hairline above Progress notes (recommended)
- Measure row (Friends using it, 5 of 8 by 31 Jan) and Habit rows drawn once; 'worked on 4 days this week' stated once in the header meta (recommended)
- Progress notes: latest 3, then '11 earlier notes' button expanding in place and 'Show fewer' folding back (interactive, aria-expanded) (recommended)
- Short dates (12 Dec); one mood marker per note: a ring with an inner disc that grows from rough to great, with aria-label 'Mood: good' and a one-line key, replacing word plus number (recommended)
- Edit as ghost button; Deactivate and Delete (red text only) in a More menu, no confirmations (recommended)
- Sub-goal tag shown as small muted line under a note instead of a dotted date line (recommended)

Open questions:
- Is the mood marker (fill size only, no colour) distinguishable enough at a glance, or should it also show the word on hover/focus only? Currently title and aria-label carry the word.
- The measure 'Friends using it 5 of 8 by 31 Jan' and the two Habit rows come from the earlier exploration board, not the shared sample data; confirm they are the intended sample content.
- The History calendar was omitted from this board to keep it lean; should it be drawn between Habits and Progress notes?
- Is the 'Mood: the fuller the circle, the better the day' key line wanted permanently, or only until the marker is learned?

### Money
- Page 1 fills itself + pages by pinning; swipe between pages (owner; not drawn on Money, a single page)
- Shell copied from A-SHELL unchanged: Money is current, plain link, no caret; Focusing chip shown; Aasish menu holds Settings and Log out; Conversation rail with Jarvis, New chat, collapse chevron (recommended)
- Money page order: title + month stepper, Available figure with Electricity due beside it (no card), filter row as quiet text tabs, day-grouped feed (recommended)
- Feed rows carry only a date, so no times are shown, as in the exploration boards (recommended)
- Rows selectable: round check shown on hover/focus or once anything is selected; shift-click range; day header is a button that selects or clears the day (recommended)
- ONE selection bar: count + total, field Say what these were, Send, More menu holding Tag, Head, Comment, Not mine / My share, Discuss with Jarvis, plus clear (recommended)
- Submit applies at once, no confirmation: a single word becomes a Tag, a Head name becomes a Head, a phrase or free text becomes a Comment; rows update in place; the selection clears; ONE grouped Undo lives in the rail reply only, so no duplicate toast (recommended)
- MoneyTell: matched by date and merchant, honestly stated in the reply (no time on payments); BigBasket and Starbucks left out; matched rows highlighted and tagged in the feed; reply has the list, Undo and Not these (recommended)
- Done/skipped strike styles are not used on this page; red is not used (no delete here); gold not used as text (recommended)

Open questions:
- The brief says '6 selected · ₹6,700', but the sample amounts for Starbucks to Uber on Sat 12 Dec sum to ₹6,760, so the boards compute the total from the rows (₹6,760). Change one sample amount if ₹6,700 must appear.
- Selection clears after Send; should the rows stay selected so a second word can be added?
- Not these only clears #party and asks which rows were the party, since no new mode or picker is allowed. Is that enough?
- Tag, Head and Comment are inferred from the typed text (single word = Tag, Head name = Head, phrase = Comment); the real classifier rules may differ.
- Is the tinted row highlight on MoneyTell enough, or should newly tagged rows also say Tagged just now?

### Notes
- Look A, Warm paper sharper, tokens from the kit (owner)
- Shell identical to A-SHELL: Planner marked current, no gear, no Jarvis toggle, Aasish menu, running chip, rail with Jarvis/New chat/collapse (recommended: rail example exchange set to a Notes request)
- Page 1 fills itself + pages by pinning; swipe between pages: not applicable to Notes, nothing drawn (owner, no effect here)
- Bug 1: New note popover is a 360px (max viewport-48) box-sizing:border-box form, all fields 100% width, no overflow; opens from the New note button (recommended)
- Bug 2: dialog is a flex column with fixed header (title, close) and footer (Edit, Favourite toggle, Delete); only the body scrolls (recommended)
- Bug 3: card previews clamp to 4 lines with ellipsis (-webkit-line-clamp:4) (recommended)
- Bug 4: overflow-wrap:anywhere on cards, dialog title and body, long URL shown wrapping in the dialog (recommended)
- Bug 5: tags keep their own casing, neutral sentence-case chips (recommended)
- Bug 6: Escape in edit mode returns to the note and shows a toast 'Draft kept · Discard'; no confirm dialog (recommended)
- Bug 7: tag over 50 characters shows inline 'Tags can be up to 50 characters' via aria-describedby with aria-invalid, umber (red reserved for Delete) (recommended)
- No white cards: note previews are borderless buttons grouped by space, hover tint; menu-surface treatment only on popover, dialog, toast (recommended)
- Delete is red text only, no confirm (Undo pattern assumed via toast) (recommended)
- List switcher button, search field and Favourites only toggle sit in one row; counts shown once under the title (recommended)
- Interactions: New note toggles popover, Edit enters edit mode, Escape in dialog (edit shows Draft kept toast, view closes), X closes dialog, Aasish menu and rail collapse work

Open questions:
- Does Delete on a note need a toast Undo copy ('Deleted Houseboat booking · Undo')? Drawn only as red text button; toast not drawn.
- Should the list switcher open a menu of lists plus 'New list'? Menu not drawn (closed state only).
- Is 'Remove from favourites' in the dialog footer acceptable, or should Favourite be a star in the header?
- Draft kept: should the draft persist across reloads or only while the page stays open?

### Tasks
- Look A "Warm paper, sharper" tokens throughout (owner)
- Page 1 fills itself + pages by pinning, swipe between pages (owner; applies to Today home, no Tasks-specific surface)
- Recommended: the page title is "Tasks" in Fraunces and the Week/Board switch is a segmented tablist. The current app uses the two view names as the serif title.
- Recommended: global shell kept identical, with the running chip, the Aasish menu and the collapsible rail. The rail's example exchange is set to this week's plate and the carried-task coach question.
- Recommended: one sticky filter block. Search plus an "Ask Jarvis" ghost button sits on top. Below it are Priority, a life-area segmented control (All, Work, Personal), All goals, Due and Scheduled. The count, "Select all" and "Clear all" are at the right. There is one hairline under the block and the sparkle emoji is removed.
- Recommended: Week view keeps the real structure. It has a week stepper (7 to 13 December), the quota line "Meditate · 1 of 3 this week", and day sections that only show days with tasks, with Today last. Each day has a sentence-case heading and a count.
- Recommended: task rows replace cards. There are no white cards, and each row is a 56px check, title and one meta line. The meta line holds #ref, life area, priority, goal, repeat, carried, comments, and done, Skipped or Missed. The estimate sits at the right. Uppercase badges become plain meta text. Done is an ink strike, skipped is a dashed strike plus the word Skipped, Started is an umber word with no clock, and a Missed recurring occurrence has no check.
- Recommended: Board view keeps the six status columns (Pending review, Backlog, Scheduled, In progress, Done, Skipped) with count headers. They form a responsive grid, 3 across by 2 down at 1440. Pending review rows show Jarvis's reason as a quiet italic quote. Backlog shows 4 of 23 with a "Show 19 more" ghost button. Scheduled rows show their day and due date.
- Recommended: selection uses a small square control per row (revealed on hover or focus, always visible once selected) so it does not read as the done circle. The bulk bar appears while anything is selected: Complete, Reschedule, Defer, Priority, Life area, Delete (red text), Clear selection. Delete shows a toast with Undo instead of a confirm.
- Recommended: working interactions are the Week/Board tabs, the done check (toggles the strike), the life-area filter (updates counts), Select all, row select, bulk Complete, and bulk Delete with Undo.
- Recommended: Skip and More controls sit on hover or focus for open rows only.

Open questions:
- The current filter bar shows every active filter as a removable chip (Priority, Due, Scheduled, goal, parsed search). I drew no chips because the mock has no active filters. Should the revamp keep chips under the filter row once any filter is set? The life-area control already shows its own state.
- The six-column Board wraps to 3 by 2 at 1440 (about 320px per column). The current app likely scrolls the six columns sideways. Do you prefer the wrapped grid, or a horizontal scroll with narrower columns?
- The Priority, Goal, Due, Scheduled, Reschedule, Defer and Life area menus are drawn as closed buttons only (the Popover menu pattern from the kit would apply). The task detail and quick-add modals are not drawn here.
- Week view shows only days with tasks (Fri, Sat, Sun in this sample). Should it keep the current rule of also listing empty past days, or is hiding them right?
- The Pending review reasons for Renew passport (55 days, from the glossary example) and Replace desk lamp (a Tuesday journal mention) are illustrative copy, as are the extra sample tasks (#109, #118, #126, #131, #135, #147 and others) beyond your sample data.

### Calendar
- Look A, Warm paper sharper, tokens from look-A-Tokens (owner)
- Page 1 fills itself + pages by pinning; swipe between pages (owner) - not applicable on this desktop board, nothing drawn that contradicts it
- Global shell copied from A-SHELL: top bar, running chip with Finish only while a Focus session runs, no gear, Aasish menu; rail example exchange set to the Calendar (recommended); Planner is the current nav item (recommended)
- Page title Calendar in Fraunces, date stepper plus All/Work/Personal segmented control kept from the real header (recommended)
- Start focus button omitted while a session runs; Finish lives once, in the top-bar chip, and the running block on the grid shows a gold dot and 17:38 - now instead of repeating the timer (recommended)
- Day grid 08:00-22:00 at 64px per hour; focus blocks are chip-tint fills, the meeting (Call home) is an outlined block, labelled Focus block / Meeting in sentence case; no coloured left borders (recommended)
- Done focus block uses the ink hand strike with done 11:40; Now line in umber with gold dot (recommended)
- Not scheduled rail on the right, one hairline on its left, tasks as plain rows with drag handles: Talk about maid, Fish tank clean (Started), Evening run or badminton (Repeats daily); Complete Jarvis UX revamp is shown once, attached to the running block (recommended)
- Grid hours use light #e6dfd0 lines as the one structural exception to the single-hairline rule (recommended)
- Added sample blocks 10:40-11:40 Plan Kerala trip (done) and 20:30-21:15 Fix bugs to show states; no new features (recommended)

Open questions:
- Is an extra gridline colour (#e6dfd0, lighter than the hairline token) acceptable for the hour lines, or should the grid use only #ddd5c6?
- The two sample blocks beyond the shared data (Plan Kerala trip 10:40-11:40, Fix bugs 20:30-21:15) are illustrative; keep or trim?
- Drag is the only way to schedule a task by hand today; should a keyboard alternative be specified in the build (the board points to asking Jarvis)?
- Only the rail collapse and Aasish menu are interactive; the grid itself is static.

### Settings
- Page 1 fills itself + pages by pinning; swipe between pages (owner) - not applicable to this board
- Settings reached only from the name menu; menu drawn open with Settings highlighted (tint, bold, aria-current), separator, Log out; no gear, no Jarvis toggle, no nav item current (recommended)
- Same six sections as the app (You, What Jarvis knows, Coach, Notifications, Connections, Digital wellbeing), each with its one-line state; You is open by default, as in the app (recommended)
- Section list is plain links with a tinted current item, no white cards, no hairline besides the shell; Profile form uses underline inputs, 44px controls, Save profile as the single primary button (recommended)
- Panel shows the real Profile copy and fields only: Sex at birth, Birth year, Height (cm), Save profile, Profile complete; nothing added (recommended)
- Page title in Fraunces, everything else Inter, sentence-case labels, no letter-spacing (recommended)
- Interactive: the name menu toggles and the rail collapses/expands (shell logic kept) (recommended)

Open questions:
- Only the You section is drawn; the other five sections' panels (Memory, Coach consent and methods, Notifications, Connections, Digital wellbeing) are not mocked. Should they get boards too?
- Profile values (Male, 1992, 178) and the rail state lines for other sections are sample text; the real rail shows counts like N things or Tracking N, which I left out so I did not invent statistics.
- The Digital wellbeing Erase all data action keeps a confirm in the app today; the Undo-not-confirm rule would need a decision for that destructive, irreversible case.

### Android
- Page 1 fills itself + pages by pinning (owner): Today is the single self-filled page on the phone and carries no manual layout controls
- Two bottom tabs, Today and Jarvis, with an unread dot on Jarvis (recommended)
- Device settings in a bottom sheet from the header avatar: Pairing, Health Connect, Pause notifications while focusing, Notifications, Open Settings on web, Log out (recommended)
- Chat shows native cards for tasks, a Money card (Available, Needs a look) and a task change card with Undo and no confirm (recommended)
- Every non-native view is a quiet Open on web card with title and one-line summary, drawn for the weight chart (recommended)
- Cards use the rail tint #f1ece2 instead of white boxes; the only hairlines are the bottom-bar rule and the rule above Open Settings in the sheet (recommended)
- Touch: 16px body minimum, 48px targets, 12px floor (only in the dark legend) (recommended)
- Running chip with Finish is shown only because a Focus session runs; the chip is 56px tall (recommended)
- Dark palette derived from look A (recommended): ground #1a1713, row tint #2e2820, ink #f1ece2, secondary #d6cdbd, muted #a99f8d, umber lifted to #e3ad68, line #3a342b, gold dot unchanged #c89b63, delete red lifted to #e58a70 (not used on the board)
- Habit shown as one quiet line, Meditate 1 of 3 this week, under the add field (recommended)

Open questions:
- The Coach suggestion (45-minute focus block tomorrow) and the Goal line are not on the phone Today board. The phone Today is the list only; should Jarvis post the coach nudge as a chat message with a native task-change card instead?
- The next event (19:30 Call home) is a single line above the list; should it stay there once a Focus session is not running?
- I could not render the boards here, so heights are estimated. The Chat thread is bottom-anchored and may clip the first bubble at 844px. Please check it on the canvas.
- Bell and unread count are not drawn on the phone header, since notifications are a switch in the device sheet. Is a bell on the phone wanted?


## Challengers' pushback (shape-stage critics)
### Today/Journal/Focus/design
Shape-stage challenge, held against "Powerful but simple". Ranked by owner impact.

1. Multiple home pages with widgets, versus one home whose cards appear from data. This is the main conflict.
- Android-style pages are a new mode, a new noun ("page" or "widget"), and a setup flow. The owner rejected setup flows on Health, but has now asked for pages explicitly. The explicit, later request wins, but it should be built on existing primitives.
- Existing primitive: a widget is a View Component, and a screen is a Panel Set. Pinning is one gesture that saves a View Component into a home Panel Set.
- Only one field should be added: a stored list of home Panel Sets. There should be no "widget" noun, no gallery screen and no edit mode. Pin and Unpin should live on any View Component's menu, including those the Assistant renders in the Conversation.
- Of the 14 candidate widgets, only 3 are self-fetching today: the board, "Your day" and the weight trend. Ship those three first. The other 11 need a self-fetching wrapper each, which is real build cost.
- Recommendation: one default home that fills from data (board, running chips, an optional "Jarvis is showing" chip), plus optional extra pages created only by pinning. Page 1 always works with zero setup. This honours both of the owner's positions. A swipeable set with an editable grid is the heavier model and I recommend against it for v1.

2. Running chips.
- Today the only live clock is the focus session, held as a TimeBlock with status in_progress. It is visible only on the Planner page and in the day-plan Pane.
- Fasting, workouts and timers do not exist, so they would be new features and not widgets. Do not promise them.
- The torch analogy implies visibility everywhere. Recommend one chip in the top bar on every page, shown only while a Focus session runs. It reads "Focusing mm:ss", with End on click. Today also shows it larger on the board. This shows the fact once, because the Today copy is the large form of the same state and not a second copy.
- An in-progress task needs a status field on the board card. It has no started-at time, so no clock is possible without adding `started_at`. Recommend showing it as a marked card, not a timer, and adding no field beyond status.
- Unverified: whether a session started yesterday appears in today's day-plan read. This must be checked before the top-bar chip is trusted.

3. Removing THIS WEEK and SOMEDAY.
- The cost is real. Today the Backlog drawer opens only from SOMEDAY, and drag-to-today is the only direct way to pull a task in. The coach margin's "Add to this week" and "Worth a look" depend on those zones.
- After removal, tasks reach today through the Assistant, the Tasks page, or an "Add to today" action.
- Recommendation: remove both sections, as the owner asked, but keep one small "Backlog · N" entry that opens the existing drawer. Keep a trimmed coach margin (observation, "Add to today", Discuss). Do not add a new picker.

4. Discuss on needs_ok notes.
- Discuss on needs_ok is cheap, because Discuss is already a user turn in the Conversation. The hard part is the owner's phrase "tell Jarvis exactly what to do". If the Conversation can only advise, the note stays pending until the owner taps it, which contradicts the ask.
- The Conversation must be able to settle the note by approving it, choosing a choice, or declining it. The existing primitive is the Capability that executes the pending action. A new `journal.settle_note` Capability is a small backend addition, not a new noun.
- Recommendation: show Discuss on every state, including resolved, which today has no text and no Discuss at all, and add the settle Capability.

5. Packed notes versus inline notes.
- Today each note is level with its source line, so gaps appear. Packing breaks that spatial link.
- Packed with a number on the line and the same number on the note (and hover highlight) keeps the link at the least cost to the editor mirror.
- Inline notes (under or beside the line) keep the link perfectly but push the text around. They also fight the editor's flow.
- Recommendation: pack in the margin, with a numbered marker at the end of the source line. Hover highlights the line. This also answers "no gaps".

6. Date navigation.
- The month grid is about 320 to 365px tall, and the editor starts 520 to 600px down the page.
- `GET /journal/dates` and the `useEntryDates` hook already exist and are unused, so marking days that have an entry needs no backend work.
- Marking days with notes waiting for OK needs one added field on the dates response (`needs_ok_dates`).
- Recommendation: a one-row week strip as the default, with the month in a popover. Mark entry days, and mark needs-OK days only if the owner values it. The reflection dots can go, since reflections appear on the page itself.
- Keep arrow-key navigation and future days.

7. Focus Day view.
- The cost is small: add `day` to `FocusPeriod` in four places, and `period_bounds` returns `(d, d)`.
- Rip
### Health/Goals/Money
Challenge per finding, grounded in the findings above. I did not re-read the repo.

H1 Charts. This is a fix, not a new concept. The page already has one chart function (HealthCardChartView) that is distorted (preserveAspectRatio="none" on 240x64 stretched to about 650px), has no axes, values or units, and plots x by index instead of date. The richer WeightTrendChart, DietChart and DeficitChart already exist, and WeightTrendChart is the only one with a live consumer. Pushback: do not build a chart gallery or per-card chart modes. Make the card chart honest: a true aspect ratio (measure the width, don't stretch), a date x-axis, min/max/latest labels, the target labelled, the 7-day average (ma7, already returned) over raw points, and tap or hover to read a day. Show each fact once, so the card's footer text and the chart labels must not repeat each other. The five exported-but-unused chart components are dead code, so delete them or reuse them as the expanded view. Do not keep both.

H2 Widgets. The primitive exists: a View Component pinned to a page. The challenge is that Today's plan and Health must share ONE pin gesture and ONE storage shape, not two widget systems. Recommend one "Pin to page" action on a Pane view, plus asking Jarvis, with no gallery and no edit mode. Health's existing "Pin to top" is ordering and clashes in name, so rename that to "Move to top" or drop it. Widgets are pinned View Components rendered above or among the fixed cards. The fixed cards (Weight, Food, Sleep and so on) stay as the default and are not replaced, because replacing them is a new mode. A Health card is not a widget. Only reword the GLOSSARY.md entry if Today's run agrees, so coordinate it. Storage should be per user per page in the existing UserSettings JSON (a field, not a table).

H3 Done, delete, archive. Three verbs for one noun is the exact "powerful but simple" violation. Archive and Hide are the same thing (Hidden line). Done (resolved) is a real state change with meaning, because the condition is over and can recur. Delete is trash. Recommended: two verbs. "Resolved" is the state, and it is reversible with "Reopen". "Hide" is the existing per-viewer Hide, relabelled "Archive" only if the owner insists. Delete is the existing soft-delete-with-Undo pattern used elsewhere (a deleted_at column is only a field). Do not hard-cascade-delete episodes. Do not add a confirmation, use Undo. Jarvis capabilities to resolve, reopen and delete are a follow-up, ranked after the UI verbs, because ADR-0062 limits the Assistant to log_episode today.

G1 Progress notes. Real data is small (max 7 notes, sparse), so the problem is unbounded growth plus sameness. Pushback: do not build a timeline strip or a per-goal digest. A generated digest is a new stored noun. Cheapest fix is "latest 3 plus 'N earlier' expand in place". Also: drop the redundant mood number (the word plus 'n of 5' shows one fact twice). Use a short date without the weekday or year when it is the current year. Add a thin left rule so notes read as entries. Show a parent goal's rolled-up notes labelled by sub-goal name. Surface the notes higher than the bottom of the page only if the owner says position is the complaint.

N1 Notes bugs. I have no findings for Notes in the context above. I cannot rank or challenge them. Pushback on the process: this stage should have a concrete bug list from a Notes audit before the interview. Do not ask the owner to enumerate bugs. Treat N1 as an audit-then-fix task and fold the list into the build plan. It needs no design decision.

M1 and M2 Money select and say. Reuse the primitives: select rows (copy the Tasks BulkActionBar pattern, generalising its hard-coded BulkVerb union), then say it to Jarvis. No new mode and no new noun. The hard problems are three.
(1) Time of day. Rows hold only a date (occurred_on), so "evening" is unqueryable. Do not add time storage first. Resolve "yesterday evening" to the date, let Jarvis list the day's rows and pic
### Android/top bar
Four points, in order of importance.

1. The premise that this is a build from zero is wrong. Chat, Today, the bell and three native cards already exist. This is a prune plus a polish, so keep the scope to that. Tell the owner the main risk is adding screens, not missing them.

2. "Show mobile UI like the web Pane" is the weak part of the idea. Native versions of every View Component recreate the web registry in Kotlin, and the two will drift. The planner.dayPlan id is already drift: it is in Android but not in the backend. Render natively only what the owner asks on the phone (tasks, confirmation, Money). Make everything else a clear "Open on web" fallback. Add a test that checks the Android ids against the backend registry.

3. The journal fallback card is a real bug. It offers a save that the backend rejects for device tokens. Delete it or route the write through the Conversation. Do not widen token scope without sign-off.

4. On web, the Jarvis rail toggle belongs on the Conversation itself, not the nav bar and not the user menu. Moving the Settings gear into the user menu breaks two e2e shell probes and eight AppShell tests that find the toggle by the name "Jarvis". Budget time to update them. Keep an accessible name on any new icon-only control.

Also challenge "Revamp completely". The code that is most worth deleting is the 1,500-line focus-pause split and the settings toggles. The code that is most worth keeping is the code the web cannot do. Say so before any design work starts. The README is stale and should be fixed in the same change.


## Key facts from code analysis


### today
**Real labels and nouns to use**
- Top bar: "Today", "Reflect ▾" (Journal, Focus), "Health", "Planner ▾" (Tasks, Calendar, Goals, Notes), "Money ▾", bell, settings gear, "Jarvis" toggle, "<user> ▾" with "Log out".
- Right-zone empty text: "Ask Jarvis to bring something into view."
- Rail collapsed state: a "J" button, with a gold unread dot for a new assistant message.
- Board header: "Today's board", plus the button "Put today on the calendar" (disabled when TODAY is empty).
- Fold bar: "This week & Someday · N · Show".
- Backlog drawer button and the zone names TODAY, THIS WEEK, SOMEDAY, CROSSED OFF.
- Card actions:
  - Icon buttons: "Drag T-1043", "Complete <title>", "Restore <title>", "Card actions for T-1043".
  - Menu: Open details, Move earlier, Move later, Move to THIS WEEK / SOMEDAY, Complete, Restore, Card colour (Automatic + four swatches).
  - Card text: reference (T-1043), title, estimated minutes, repeat badge ("Daily"), day token ("Tue, Oct 27"), "Jarvis added this", carried-days mark, "Missed · 2 · owed · 1" evidence line.
- Coach margin: "Why this?", "Dismiss observation", "1 more observation", sections "Add to today" / "Add to this week" / "Worth a look", per-suggestion "Open task", accept button, "Discuss".
- Running pill, as in the Pane today: gold dot, "Focusing", `mm:ss` in mono, "·", "End".
- Toast with Undo after every board write (ambient actions).

**States to mock**
- Home idle with the board.
- Home with a running focus session chip, and with an in-progress task chip (needs a new `status` on the board card).
- Done row struck through in place, skipped row dimmed in place with Restore, and the undo toast.
- Today empty ("Nothing today" note), and a long TODAY that scrolls.
- Home while Jarvis has a Pane open: a "Jarvis is showing: <titles>" return chip, and the Panel Set open after tapping it.
- Rail open (about 36% width, at most 380px), collapsed, and mobile (compact bar "Jarvis · N messages" with a Drawer).
- Phone list reduction with up/down in place of drag.

**What data exists today versus not**
- **Exists:** board zones and counts; quota and evidence blocks; carried days; note colour and `added_by`; repeat label and series id; day plan with the running block's `starts_at`, `block_type` and `status`; the capabilities `tasks.complete`, `tasks.skip`, `tasks.board_update`, `planner.finish_focus` and `planner.complete_slot`.
- **Does not exist (needs additive fields or work):** a task `status` on the board card; any `started_at

### journal
MOCK-UP SPEC FOR THE JOURNAL PAGE (real labels, actions, states, data)

REAL STRINGS TO USE
- Top stack today: DayLine (one quiet coach line, hidden at zero), month calendar card, SectionLabel date e.g. "SUNDAY, DECEMBER 13", hero heading "How was today?" or "How was that day?", then the editor (placeholder "Start writing…", serif 15px, max 640px).
- Status text: "Autosaving…" / "Saved" (today), "December 12, 2026 · 142 words" (past). Button "Read this entry" (past days only, when extraction is pending/stale/failed) / "Thinking…". Extraction label (past only): "extracted", "needs refresh", "extraction failed", "not extracted".
- Prompts ("Jarvis asks"): up to 3 dim serif rows each prefixed "+"; aria "Answer: <question>". Above the editor while empty, below once there is text. Tapping writes a "Jarvis asked: ..." line (italic, gold left rule).
- Folded margin button (narrow, under 920px page width): "3 things from this entry" / "1 thing from this entry".
- Reflections: "Your day" (narrative + italic question), "Your week" (Sundays only: narrative, patterns bullets, "Done that week", wellbeing categories/distractions, italic question), "Your month" (1st of month: previous month). Weekly review card: "Weekly review / Review the week / Start the review" (Sundays), or "Weekly review / <step title> / <start> to <end>" with steps What happened / One pattern / One change / Next week's behaviour, "The week is set", and "Keep it as a lesson".

JOURNAL NOTE STATES AND ACTIONS (real)
- done: label (e.g. "Logged a 5k run", "Task: Call Mum"), actions "Undo" (only if an assistant action exists) and "Discuss".
- needs_ok with choices: micro text "needs your OK" + one button per choice (e.g. "Saturday", "Sunday", "Leave it"). Today these exist only for unclear intentions. NO Discuss today.
- needs_ok with a staged destructive action: "needs your OK" + "Approve" / "Reject". NO Discuss today.
- undone: dim "Undone". declined: dim "Left alone". resolved: label only.
- Every note on a past day is needs_ok.
- Discuss today sends into the rail: Can we talk about "<label>"? It came from this line in my journal: "<source_line>". Requested: Discuss on every state, including needs_ok, the moment it appears. To make Discuss useful it must carry the note id and choice ids, and a new Capability (journal.settle_note, wrapping notes.choose) must exist so the Conversation can settle the note. Mock the result as the note changing state in place with no animation.

MARKS / PACKING
- Margin 

### focus
**Focus page mock-up spec (Week, Month and the new Day)**

All names below are real code labels. Desktop first. Max content width is `max-w-4xl` with `px-6 py-8` (`Focus.tsx:129`). Cards must still stack on narrow screens.

**Header (exists):**
- H1 "Focus".
- A "Period" button group, today Week | Month. The active one is `gold-outline` with `aria-pressed`. Add "Day" here, order Day | Week | Month.
- Prev/next arrow icon buttons, labelled "Previous week/month" and "Next week/month". Day needs "Previous day" and "Next day". Next is disabled when the period includes today.
- A period label: "12 Dec – 18 Dec" for week, "December 2026" for month. For day, something like "Sun 13 Dec".
- The period and start are in the URL (`?period=day&start=2026-12-13`).

**Week view, the sections that exist (keep unless told):**
1. This week's change card ("No change set yet" when empty).
2. Five figure tiles (2 cols narrow, 5 cols wide):
   - Focused time, e.g. "5h", sub "of 2h a day · +1h vs last week".
   - Days on target, e.g. "2 of 5".
   - Opens during focus.
   - Follow-through, e.g. "6 done · 2 dropped", sub "Before: …".
   - Check-in focus, e.g. "3.8".
3. Card "Focused time": 7 day bars, a dashed "Target 2h" line, weekends lighter, the current day labelled, and a marker under the day the change started.
4. Card "Distraction during focus": two bar charts side by side, "Opens a day" and "Minutes a day", both red.
5. Card "Where your time went": one summary line (e.g. "3h 20m · 41 opens (+20m and -5 vs last week)"), two grey charts, and a per-app list ("YouTube — 45m · 12 opens · +10m"). It is neutral and never red.
6. Card "Why you opened them during focus": themes with a count chip, an italic quote, and one button ("Mark as work", "Ask Jarvis" or "Make this next week's change"). The empty state reads "3 of 10 answers so far".
7. Card "Next to try": a coaching pattern with Make-change and Ask Jarvis buttons.
8. **Best hours: REMOVED.**
9. Target strip: "2h of focus a day" with an optional gold button such as "Raise to 2h 15m". The offer is never auto-applied.
10. **Today card: REMOVED from Week, and also from the current Month unless the owner says otherwise (see questions).**
11. Card "What works for you": lessons with where they were saved.

**Month view:** the same, minus Best hours. The bars become 28–31 compact columns.

**New Day view, built only from data that exists.** Suggested job: "How did this day go against what I planned, and what broke it." Cards:
- **Da

### design
Mock-up designer brief for the new design system (nothing is applied to the real system until the owner picks).

REAL CURRENT LOOK to mock against: page bg #faf7f2 (warm cream), rail #f6f2ea, white bordered cards with 8px radius, 1px #e4ddd1 borders, gold #c89b63 accent, near-black #2d2a26 primary button with cream text, Fraunces serif for display/hero/section/prose/quote, Inter for everything else, body 14px.

REAL COMPONENT VOCABULARY the mocks must use (existing primitives, same names): Button (primary, gold, gold-outline, ghost, danger, danger-text, text; sm/md/lg), IconButton, Card (default, subtle, high=red left bar, ai=gold left bar), Chip (neutral/gold/danger/outline; micro uppercase variant), LifeAreaChip (Work/Personal), Text (prose, quote, body, body-strong, label, muted, dim, micro), Heading (display, hero, section, rail), SectionLabel (9px uppercase tracked dim), Input/Textarea/Select/InlineInput/Field, OptionRow, Toggle, Banner (info/danger), EmptyState (italic dim "—"), Divider, ProgressBar (3px), Modal, Drawer, Popover with MenuItem/MenuLabel/MenuSeparator, Toast, DateRangePicker, Spinner. Board card tints: cream, sand, butter, clay, sage (warm only).

DATA THAT EXISTS: Tasks, Board cards with the five tints, Journal notes, Focus sessions, life area (Work or Personal), priority (high shows red bar), Conversation in the rail, Panes, Panel Set, View Components, Comments. Do not invent new nouns or modes.

CONSTRAINTS TO SHOW IN EVERY MOCK: warm palette only (one muted sage green allowed today, so confirm or drop), no green success or amber warning, absences quiet, desktop-first and no breakage when narrow, GLOSSARY wording, and show each fact once.

PROPOSE 2–3 whole-system directions (not tweaks), each as a token table plus a specimen sheet. Each specimen sheet should show:
1. A type ladder on a cream surface. State the minimum text size (recommend 12px or more; avoid 9–10px) and the serif-vs-sans split.
2. A text/accent contrast swatch row with ratios. Required fixes: dim text at 4.5:1 or better (about #6f685e or darker), an AA gold for text (about #8f6a35 or darker) kept separate from a decorative gold fill, red text at 4.5:1 or better, and a focus ring at 3:1 or better.
3. Surface treatments: bordered white card vs tonal borderless cards vs hairline-free grouping, with fewer lines.
4. Button, chip, input, icon button and toggle at proper desktop sizes.
5. A section label: uppercase micro vs sentence-case.
6. Today-board sample rows coveri

### health
DESIGNER SPEC for the Health page mock-up.

REAL labels and strings on the page today:
- Title "Health" (hero); for a shared record "<Name>’s health" plus a profile pill (`HealthProfileSelector`).
- Sections: "Needs attention" (max 3 link rows), a "Today" line ("Today · Weight 72.4 kg · Food 1,850 kcal · ..." max 4 figures, each scrolls to its card), cards, "Hidden: Food, Sleep  Show", "Resolved: Back pain, Migraine".
- Card kinds, in server order (pinned, goal-linked, needs-attention, recency): Weight, Food, Sleep, "Steps & workouts", Cycle, and one card per open Condition (chip "Body" or "Mind").
- Card anatomy: title + latest value (e.g. "Weight 72.4 kg", "Sleep 6h 40m", "Food 1,850 kcal"), a "⋯" menu (Pin to top / Unpin, Hide), one computed sentence ("Down 1.2 kg over the last 30 days.", "Under target on 9 of 14 logged days", "Averaging 6h 52m; short of 7h 30m on 6 of 14 nights."), one tiny chart with its range at left ("30 days", "14 days", "14 nights", "12 weeks", "13 weeks", "Last 4 cycles"), a footer of ·-separated items ("Last weigh-in 2026-12-12", "Target 7h 30m", protein vs 1.2 g/kg and fiber vs 25 g, "Visit brief", "Episodes ▾", "Day ▾"), a goal footer ("1.7 of 4.1 kg lost · On pace · Run 3/4 this week"), and an empty line ("Nothing logged today. Tell Jarvis your weight.").
- Day ▾ expands in place: meals of a day with "‹ Earlier / Later ›" stepper, or "Today's workouts". Episodes ▾ expands the last 10 episodes ("Sat, Dec 12 · severity 4 of 10", note) each with an edit/delete editor, then buttons "Mark as resolved" and "Merge into another condition" (owner or manager only).
- Day-one card: "Nothing here yet" with four example sentences and a Health Connect link. Error banner: "Couldn’t load your health page. Please try again." Empty: "No cards to show. Tell Jarvis what you ate, how you slept, or what’s bothering you."
- The page is read-only: there is no add form, no Capture button. Logging happens in the Conversation. Health prompts (up to 3 chips above

### goals
Goals page detail pane, bottom section "Progress notes" (SectionLabel, under Habits and History).

Real labels and data:
- Each note has a date, a body (short prose, 36 to 180 characters in real data), a mood 1 to 5 and, for a rolled-up sub-goal note, the sub-goal name.
- Current rendering per note: muted date "Wed, Nov 26, 2026" (plus " · Sub-goal name"), the prose body, muted "felt good · 4 of 5". Moods are rough, low, okay, good, great.
- States that exist: loading, error ("Couldn't load progress notes." with a "Try again" button), empty ("No progress notes yet.").

Real counts:
- Busiest real goal has 7 notes. Parents roll up their sub-goals' notes and can reach 15 to 20 or more.
- Cadence is about one a month. Notes are sparse and short.

Mock a recommended variant:
- Section shows the 3 newest notes.
- A ghost button "4 earlier" expands the rest in place, with "Show fewer" to fold back.
- Date reads "Nov 26", with the year only if it isn't this year.
- Mood becomes a small coloured dot or single word (the "n of 5" goes away).
- An optional second variant adds a one-row dot strip above the list, one dot per note placed by date and coloured by mood, the newest open.
- It also needs a narrow stacked layout, where the grid collapses and the dot strip scrolls.

Exists vs not:
- Exists: note date, body, mood, sub-goal name, newest-first order.
- Does not exist: a per-goal digest or summary, a week or month grouping field, a note count or limit in the API, a note author or source shown in the UI.
- Weekly and monthly whole-life summaries exist but are not per goal and are not shown on Goals.

### money
**Money page, selection mode without a mode.** Keep the existing page: Today strip, month stepper with cash-flow summary, Where it went column (Heads and Tags as filters), spending trends card, feed (filters All / Spending / Invested / Moved / Family / "Needs a look (N)", day-grouped rows). Real row content: Head initial mark (or ⇄ for transfer, ↗ for investment), title, subline (account · place · share line), chips (Head, #tags, Cashback), right-aligned amount. A "Needs a look" row has a cream background and a second line with the question plus "Answer ›".

**New (design proposal):**
- A leading round checkbox on each row (hover on desktop, always shown on narrow) and a day header "Select day". Ticking any row raises a floating dark bar at the bottom centre, like the Tasks `BulkActionBar`: "N selected · Tag ▾ · Head ▾ · Comment · Not mine / My share · Discuss · ✕". Delete stays in the row drawer only (it is destructive).
- The bar includes a one-line input "Say what these were for..." (placeholder example "had a party yesterday evening"). Submitting sends the selection plus text to the Conversation (it opens or reveals it). The Assistant replies with a result card, "Tagged 7 expenses #party · Undo", rather than asking.
- After a write: a toast, "Tagged 7 expenses. Undo" (a single grouped undo). Rows update in place. Selected rows keep the selection until ✕.
- Grouped questions in the feed: instead of one cream line per waiting row, a group card, "5 payments, Sat evening, Goa. Same occasion?" with one-tap options (#party, #goa-trip, Dining, Not sure) that answer all of them, plus "Answer in Conversation".

**States:** nothing selected (no bar); 1..N selected (bar shown); busy (bar buttons disabled, "Applying..."); error toast "That didn't go through. Try again."; select-all within the filter (mirrors Tasks "Select all"); narrow (bar full-width at the bottom, verbs wrap, Discuss first).

**Data that exists:** date (no time of day), title, merchant, counterparty, acco

### android
Phone mock, two tabs plus one sheet.
1. Chat (home). Header: "Jarvis" in Fraunces on the left, a bell with a count badge and a small person icon on the right (the icon opens the Device sheet). A transcript of Conversation bubbles. Assistant replies stream in. View Components show as full-width cards under the reply: a Today's tasks card (checkable rows, a "+3 more, see Today" link), an Available money card (large number, then 4 itemised rows), a Needs a look card (payment, evidence line, 3 answer buttons), a Sleep card (last night, quality chip, a Log sleep button), a Weight trend card (sparkline plus value) and a Confirm action card (Approve and Cancel). Cards are on the white card surface at 12-16dp radius. Touch targets are at least 48dp. Quick-reply chips sit above the composer. The composer is pinned at the bottom with a text field, a mic icon and a send button. The attachment menu stays behind a plus icon.
2. Today. A single scrolling column. At the top, "Now" (the current block, with Complete and Snooze), then the coaching day line, the rest of the day's blocks, and Tasks with an Add task row. A floating "Ask Jarvis" pill returns to Chat.
3. Device sheet. A bottom sheet with a Paired row (status plus Re-pair), permission rows (Usage access, Display over other apps, Health Connect, Notifications), a Focus pause row (on/off, plus "Set up"), and About. It has no coaching or notification toggles.
The bottom bar has two items, Chat and Today. The focus pause overlay and check-in screens stay as they are but pick up the new type sizes (body at least 14sp, labels at least 12sp).

### Font
frontend/public/fonts/Fraunces.woff2 is a 1.6 KB HTML page; the live app has always rendered Georgia for 'serif'.


## Verified code-health findings (67; confirmed or likely)
- [Web · shell & conversation] Design: Every streamed token re-renders the whole shell: one unmemoized context value carries streamingText and the stable state together — Split the context into a stable slice (panelSet, idleViews, send, clear, the start* seeders, the actions) and a transcript slice (conversation, streamingText, t (redesign replaces)
- [Web · shell & conversation] Bug: Failed send loses the user's message, and a throw in the finally block leaves the Conversation stuck streaming — Make send return success or failure so handleSend restores the draft on error. Reset the local streaming state first, or put the awaits in their own try/catch s (redesign replaces)
- [Web · shell & conversation] Bug: Enter sends while an IME composition is active, and the transcript smooth-scrolls on every token — Skip the send when isComposing is true. Scroll with behavior "auto" while streaming, and only auto-scroll when the user is already near the bottom. (redesign replaces)
- [Web · shell & conversation] Duplicate: The rail collapse state machine is duplicated across three states, a `mobileConversationOpen` flag that the desktop branch also writes, and per-route sets — Collapse it to one `railOpen` state keyed by `isMobileLayout` and route (or a single Map<routeKey, boolean>). Drop the mobile-only setter from the desktop PaneR (redesign replaces)
- [Web · shell & conversation] Duplicate: The settings link and the logout button are each built twice in TopNav, and the mobile menu has no user-menu parity — Make one account menu (name, Settings, Log out), used by both layouts. Drive both the desktop and the mobile nav from the same VERBS. Give Money `items: []` lik (redesign replaces)
- [Web · shell & conversation] Unused: liveConfirmations is state that nothing reads — Delete the state, its two setters and the returned field.
- [Web · shell & conversation] Unused: startSessionResolution, seedSessionResolution and the pane-only `form` registry machinery have no production callers — Delete the unused registry exports. Drop `form` and `title` from ViewComponentDef, or make the Panel Set actually enforce `form` (that is only worth doing if th
- [Web · shell & conversation] Duplicate: Three identical seed-and-surface callbacks, and BoardCoachContext is a one-field wrapper around `send` — Add one `seedAndSurface(seedFn)` helper. Delete BoardCoachContext and have the board call `useConversationSpine().send`.
- [Web · shell & conversation] Design: BellCard.tsx is a grab-bag: it holds the detail renderers that the suggestion-review View Component imports, and `components` and `viewComponents` import each other — Move the details and provenance code to something like `viewComponents/suggestionDetails.tsx` (or `components/suggestion/`). Keep BellCard as just the list row. (redesign replaces)
- [Web · shell & conversation] Bug: The bell dropdown steals focus every time the suggestion list refetches — Focus the first item only on the open transition (`[open]`), not on data changes. Simplify the toggle to `setOpen(o => !o)`.
- [Web · shell & conversation] Design: AssistantConversation owns data fetching and View Reference construction for the memory door, and duplicates the Undo button — Extract an `useOpenMemoryInPane` hook, or ideally let the server emit a `memory.list` view reference so the Conversation just calls `openInPane`. Fold the two U (redesign replaces)
- [Web · shell & conversation] Duplicate: Panel Set and ViewPanel both decide what "fill" means, and ViewPanel repeats the host call in both branches — Let ViewPanel read `fill` from the registry itself and drop the prop. Move the section padding to a token or a responsive class, so the phone gets tighter gutte (redesign replaces)
- [Web · shell & conversation] Unused: Dead lib module and a deprecated-looking shell prop surface — Delete lib/jarvisNotices.ts and its test (confirm no backend or Android twin depends on it). Derive ViewComponentHostProps from ViewComponentAffordances, with `
- [Web · pages] Unused: Twelve components that no route or other component renders (about 1,450 lines) — Delete the 12 components and the 6 tests that exist only for them. Re-run `tsc` and the tests to confirm nothing breaks.
- [Web · pages] Bug: Dates built from toISOString() are UTC, so 'today' is yesterday for part of the owner's morning — Replace both with todayLocalIso() from lib/dates. Consider a lint rule banning `toISOString().slice`.
- [Web · pages] Duplicate: Local-date helpers are copy-pasted instead of using lib/dates.ts — Add one `formatDay(iso, style)` to lib/dates.ts, with a short style 'D Mon' and a long style. Make the page-local helpers call it, and make DateRangePicker, mon (redesign replaces)
- [Web · pages] Duplicate: Two near-identical Note renderers (NotesView with NoteDetailModal, and NoteListView) — Make NoteListView a thin wrapper over NotesView, or extract a shared NoteRow. Share the date helper. (redesign replaces)
- [Web · pages] Design: WhiteboardView.tsx is a 1,773-line god file, and WhiteboardCard.tsx is 503 lines — Split into WhiteboardHeader, WhiteboardColumns, useBoardDnd (collision and drag handlers) and the Board card renderers. Move the date and time helpers to lib/da (redesign replaces)
- [Web · pages] Duplicate: Task cards are rendered in four separate ways — Define one TaskRow primitive in ui/ with density and drag-handle slots, and have all four compose it. Do it as part of the revamp. (redesign replaces)
- [Web · pages] Duplicate: Two modals for one Task detail — Make onUpdate optional in TaskDetailModal, and have it accept a taskId and fetch. Then delete BoardTaskDetailModal.
- [Web · pages] Design: Native window.confirm, while the rest of the app uses the design-system confirm() — Replace it with the shared confirm(). Better still, keep the pre-regenerate text so it can be restored, and drop the prompt.
- [Web · pages] Design: Raw <button> and <a> are scattered through feature components instead of ui/Button — Migrate to ui/Button, ui/IconButton and ui/Input as each page is redrawn, and add an ESLint no-restricted-syntax rule for raw <button> outside ui/. (redesign replaces)
- [Web · pages] Design: The Today route is a stub that renders null — Render the route with a plain `element={null}` or `<Navigate>`, or have AppShell own '/' explicitly. Delete Today.tsx and its lazy import. (redesign replaces)
- [Web · pages] Duplicate: Two near-identical Goal and Task page filter and list surfaces versus their Pane View Components — Extract one GoalRow shared by the page, the Workspace and the Pane, using the lib/dates helpers. (redesign replaces)
- [Backend · tasks, journal, planner, coaching] Unused: The whole backend Widgets package and its /api/widgets routes have no client — Delete app/widgets/ and the router mount. Drop the enabled_widgets column, schema fields and capability field. Keep the aggregations that goals/aggregation.py a (redesign replaces)
- [Backend · tasks, journal, planner, coaching] Unused: Dead chain: backlog, insights and plan-week hooks, API functions, endpoints and LLM planner — Delete the three hooks, their api functions, the three routes, ai/insights.py, ai/week_planner.py and their tests. Keep service.list_backlog, which the tasks.li
- [Backend · tasks, journal, planner, coaching] Bug: Open tasks scheduled more than 7 days out are on no board zone, so they vanish from the whiteboard — Put far-future scheduled cards into THIS WEEK, or into a quiet 'Later' band. Cheapest: treat scheduled_date > today+7 as SOMEDAY with a date badge. Make zone_of (redesign replaces)
- [Backend · tasks, journal, planner, coaching] Design: 'Open' is defined four ways and they disagree; status=open includes skipped tasks — Define one OPEN_STATUSES / is_open in tasks/service.py. Use it in _apply_task_filter, the whiteboard, board.py and task_stale. Change the filter to status NOT I
- [Backend · tasks, journal, planner, coaching] Unused: Journal receipts: history-only feature still wired in: model, 306-line module, endpoint, per-GET query and response field — Remove the route, the auto_added field, receipts.py and the frontend fn and type. Keep the ExtractionReceipt table through one migration decision (drop it once 
- [Backend · tasks, journal, planner, coaching] Duplicate: Two undo-id/ref derivations for journal notes with different rules — Keep the reader's version, move it to one shared helper (for example journal/notes.py), and have both call it. Delete _REF_TYPES.
- [Backend · tasks, journal, planner, coaching] Duplicate: Three overlapping ways to complete and give feedback on a focus slot (mark done vs complete; session vs slot vs device feedback) — Delete /sessions/{id}/done and mark_session_done. Have SessionFeedbackForm call completeSlot. Return 409 everywhere. Fold the three feedback entry points into t (redesign replaces)
- [Backend · tasks, journal, planner, coaching] Unused: Unused or write-only endpoints and functions in the scoped domains — Delete the two journal routes, /tasks/completed with service.list_completed_tasks_in_range and list_completed_tasks_for_day if nothing else needs them, get_defe
- [Backend · tasks, journal, planner, coaching] Duplicate: Two reorder systems and four zone-moving capabilities for one 'move this card' gesture — Once the Tasks page is revamped onto the whiteboard, drop tasks.reorder and sort_rank (keep priority) and route all 'move' gestures through tasks.board_update.  (redesign replaces)
- [Backend · tasks, journal, planner, coaching] Design: coaching/board.py imports six underscore-private functions from coaching/service.py — Make a public select_signal(ctx, reads, *, destination) in coaching/service.py (or a signals_select.py), and have the opener and the board call it. Rename the h
- [Backend · tasks, journal, planner, coaching] Bug: Board-rank model answer is parsed without stripping markdown fences, so a fenced reply silently falls back — Use the structured-output path (or llm._strip_json_fences, made public) for the parse. Log the failure with logger.warning(..., exc_info=True). Also fold board_
- [Backend · tasks, journal, planner, coaching] Bug: Free-text task filter treats % and _ as wildcards while journal search escapes them — Use Task.title.icontains(filters.query, autoescape=True) (and the same for description).
- [Backend · tasks, journal, planner, coaching] Bug: Logging a quota completion bypasses the status-transition rule and the total-count cap — Route both existing-row branches through apply_status_transition(task, 'done'). Compute the cap from sum(coalesce(quota_count,1)) and enforce it before every in
- [Backend · tasks, journal, planner, coaching] Bug: journal read filters target lines by rebuilding a set for every line — Compute owner = owner_lines_set(entry.content) once before the comprehension. Use a dict.fromkeys or an order-preserving seen set in _target_lines.
- [Backend · tasks, journal, planner, coaching] Design: planner.finish_focus re-implements get_running_focus with a query that ignores block_type — Call get_running_focus(context.db, context.user_id) and let it filter block_type='focus'.
- [Backend · finance, health, goals, notes, notifications] Bug: Deleting a note or list leaves its comments and attachments orphaned (FK cascade never fires) — Delete the note's comments and attachments explicitly in notes.service.delete_note and delete_note_list (one service helper, called by both). Add a one-off clea
- [Backend · finance, health, goals, notes, notifications] Bug: Editing a workout's name or duration silently overwrites a user-entered calorie value — Skip the recompute when fitness_log.calorie_source in {'user','user_declared'} unless the patch also sends calories_burned. Add a regression test.
- [Backend · finance, health, goals, notes, notifications] Bug: goals.update undo cannot restore a field that was empty, and the Assistant cannot clear a field — Use exclude_unset only, and treat explicit null as 'clear' for the nullable fields (deadline, parent_goal_id, target_*, why, description). Keep None-filtering o
- [Backend · finance, health, goals, notes, notifications] Bug: Two ways to change goal status: PATCH leaves finished_at stale and accepts any string — Delete GoalUpdate.status and UpdateGoalInput.status. Keep one status path, a Literal-typed status change that owns finished_at, and have goals.update call updat
- [Backend · finance, health, goals, notes, notifications] Duplicate: Calorie estimation is implemented twice with different behaviour, and the result is assigned in four places — Make preview call one shared function (build a transient PhysicalFitnessLog, or factor out compute(name, duration, value, unit, user_id)) and add one apply_esti
- [Backend · finance, health, goals, notes, notifications] Unused: Backend Widget registry and /api/widgets routes have no consumer; Companion Rail settings still writable — Remove the two settings fields from UpdateSettingsInput and the settings read output first (cheap, no migration). Then either delete app/widgets, or move the ag (redesign replaces)
- [Backend · finance, health, goals, notes, notifications] Unused: Dead functions, classes and constants (rg shows no callers) — Delete them. Drop last_used_at in a migration or leave a note. Keep MenstrualCycleResponse only if a route will use it.
- [Backend · finance, health, goals, notes, notifications] Unused: Production code that only tests call; CAS password dual-write to a legacy encrypted column that nothing reads — Delete set_password and the two legacy columns (migration), keeping _RETRY_ON_PASSWORD in unlock_answers only. Delete set_period_role. Move grant_active_health_
- [Backend · finance, health, goals, notes, notifications] Unused: HTTP routes and web API helpers the web app never calls; the log lists are unbounded — Remove the unused routes and the unused client helpers. Or restrict owned_resource_router to the verbs actually used (update, delete). Cap or remove the unbound (redesign replaces)
- [Backend · finance, health, goals, notes, notifications] Bug: Meal PATCH changes the row without declaring the fitness Effect, so the client cache is not reconciled — Route the scalar edits through nutrition_logs.update (or call write_effect(EffectResource.fitness)). Raise a typed SkipConflictError instead of matching message
- [Backend · finance, health, goals, notes, notifications] Bug: Notification dispatch fires every overdue reminder with no staleness bound, and the inbox kind list is copied three times — In dispatch_due, mark rows with send_at older than a grace window (for example 15 minutes) as 'cancelled' instead of sending. Reset dismissed_at in schedule(). 
- [Backend · finance, health, goals, notes, notifications] Design: Note list endpoint is N+1 and loads every note just to count; the search capability reads all notes twice — Add service.count_notes_by_list (one GROUP BY) and linked-tasks-by-list batch reads and use them in both the router and the capability. Drop the duplicate list- (redesign replaces)
- [Backend · finance, health, goals, notes, notifications] Refactor: Oversized finance units: 2,400-line capability module, 280-line update_transaction, hand-copied helpers — Split capabilities/finance.py by concern (summary and list, expense writes, review, bills and renewals, salary and accounts) and put the shared view builders in (redesign replaces)
- [Backend · finance, health, goals, notes, notifications] Design: Goals domain hand-copies fitness and Health Connect table schemas to avoid a domain import cycle — Invert the dependency. Have fitness (and nutrition) register measure readers with goals through a small protocol, or move the measure reads into a fitness-owned
- [Android] Bug: Failed Today fetch is swallowed and then cached as an empty day — Let non-401 failures throw out of fetchDay, so the existing catch in CachingTodaySource falls back to cache or surfaces a retry line. Keep per-route degradation (redesign replaces)
- [Android] Bug: Warm notification tap does not switch tab — Add LaunchedEffect(initialTab) { initialTab?.let { selectedIndex = it.ordinal } } in JarvisApp, or hoist selected-tab state into MainActivity. Test it. (redesign replaces)
- [Android] Bug: Bell clients are frozen at first composition, so pairing in More leaves the bell unauthenticated — Build one authenticated client holder reading prefs per call, or key the remember on the token and URL values. This is the same fix as the networking consolidat (redesign replaces)
- [Android] Bug: Chat's day source overwrites the cached Today board with lossy derived tasks — Delete CachingDaySource and have Chat's opening witness read the same CachingTodaySource, so one fetch and one cache writer feed both. See the redundancy findin (redesign replaces)
- [Android] Duplicate: Five HTTP stacks and a dozen copies of prefs/URL/token plumbing — Introduce one DeviceSession (url and token read from prefs on each call) and one shared OkHttpClient with a small bearer request helper. Port TodayApi, Wellbein
- [Android] Duplicate: ChatViewModel carries a second, dead bell implementation — Remove the pendingSource constructor param, the bell state and methods, the extra pending fetch in init and the reconnect path, and their tests. BellState stays
- [Android] Duplicate: Two day sources for one cache: CachingDaySource and CachingTodaySource — Use only CachingTodaySource and project the Chat witness from its TodayLoad.day. Delete CachingDaySource and fetchSlots. (redesign replaces)
- [Android] Design: Today and Chat screens build their own clients and sources inside composables — Move Today's load/act/coaching into a TodayViewModel behind one app-level dependency container (session, connectivity, cache, coaching), then slim the screen to (redesign replaces)
- [Android] Unused: Dead code and test-only symbols — Delete these symbols together with their tests. Keep RetryPayload only if the revamp wires it. Prune the unused tokens when the new design system lands. (redesign replaces)
- [Android] Unused: Legacy finance-capture purge runs on every launch — Delete it after one release cycle, or run it once behind a version pref.
- [Android] Design: Silent sync cursor and error handling in background sync — Advance the cursor only after the evidence is stored or uploaded, using the afterUpload logic that already exists. Return true from jobFinished(needsReschedule)
- [Android] Design: Raw Thread{} in services and an unbounded process-wide coroutine scope — Make the sync helpers suspend and run them from a job-scoped CoroutineScope cancelled in onStopJob, or move to WorkManager. Give the scheduler scope a Coroutine
- [Android] Design: Permissions and surface area exceed the phone's job — Under the 'not everything needs to work on phone' principle, decide which of focus pause, usage sync and the coaching preference mirror stay. Fold pairing and h (redesign replaces)
- [Android] Refactor: God files and stale comments — Extract a single request helper in ConversationClient and split ChatViewModel (turn streaming vs seed vs attachment) as part of the chat revamp. Refresh the out (redesign replaces)


## Notes page bugs (14 real)
- New-note popover content overflows its right edge (and long tag chip clipped) — NoteEditor's root is a fixed `w-80` (320px content box). The hosting Popover is also width={320} with className `p-4` (border-box), leaving 
- Over-50-char tag save fails with generic 'That didn't save' and form does not enforce the limit — useNotesPage.run() catches every error and sets a fixed string, discarding the API's 400 detail ('tags must be at most 50 characters'). Note
- Escape discards unsaved edits silently (edit modal and new-note popover) — Escape is handled generically: useDialogFocus calls onClose on Escape for Modal, and Popover's keydown handler calls onClose (also outside m
- Long note: modal header and footer scroll away; no visible close/edit — Modal puts `max-h-[calc(100vh-2rem)] overflow-y-auto` on the whole panel, and header, children and footer are plain block siblings inside it
- Note card preview not clamped, long body makes card huge — NotesView.NoteBody renders the full body in a `Text variant=muted` with `whitespace-pre-line` and no line-clamp, so every paragraph and blan
- Edit mode layout and footer labels inconsistent with view mode — NoteDetailModal wraps NoteEditor in `flex justify-center` and NoteEditor is a fixed `w-80`, so it is a 320px column centred in a 720px modal
- Note body in modal renders in serif fallback font — Text variant `prose` is `font-serif text-prose`, used for the modal body, and Heading `section` (modal title) is also `font-serif`. The seri
- Tags displayed in uppercase, casing lost — Chip with `micro` applies `uppercase tracking-label` via CSS, and tag chips in NotesView, NoteDetailModal, NoteEditor and the filter bar all
- Focus ring after closing modal is misaligned inside the card — On close useDialogFocus restores focus to the opener, which is the NoteBody `<button className="w-full text-left">` wrapping only title and 
- Long unbroken URL overflows note card — The body text is `whitespace-pre-line` (wraps at spaces only) with no `break-words`/`overflow-wrap:anywhere`. Chain: Card flex -> `min-w-0 f
- Note detail modal: long URL in body overflows dialog — Same cause: the modal body `Text variant=prose` uses `whitespace-pre-line` with no overflow-wrap, and Modal's panel only has overflow-y-auto
- New note popover: Body, List, Tags, Save overflow right border — Duplicate of the first bug: fixed `w-80` NoteEditor inside a 320px Popover with `p-4` padding.
- Note detail dialog does not fit 1024x768 (footer/composer below fold, overlaps nav) — Same structural cause as the sticky header/footer bug: the single scrolling panel in Modal (max-h calc(100vh-2rem)) scrolls header, comments
- Phone: long URL in note detail dialog overflows past screen edge — Same as the desktop modal-body URL overflow: no overflow-wrap on the whitespace-pre-line body text, and the Modal panel is w-full so the unb