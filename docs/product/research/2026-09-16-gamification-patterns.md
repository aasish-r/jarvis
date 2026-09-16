# Gamification patterns for recurring-slot completion (self-compassionate, non-punitive)

> Date: 2026-09-16
> Status: product-design research (no application code)
> Scope: how consumer products gamify recurring-task completion, and which mechanics transfer to Jarvis's warm, paper-toned, witness-first single-user app.
> Method: primary sources (product docs, help centers, engineering/design blogs, and the researchers' own pages). Secondary sources are used only where marked and are counted in the source list. Claims that are my synthesis, not a cited fact, are labelled **[synthesis]**.

This note is deliberately constrained by Jarvis's own design system, which already rules out most of consumer gamification:

- "No streaks on Today. Streaks punish missed days. Progress page may show forgiving consistency, Today does not." [1]
- "No green for 'success' (witness framing — nothing needs celebrating). No amber warnings (absences are gentle)." [1]
- "No bounces, no springs, no micro-interactions on hover that imply gamification." [1]
- "Witness, don't measure … Show effort and recent history, not distance from an ideal." [1]

So the useful research is not "how do we add streaks" but *how do the most successful habit products keep engagement high once they discover that rigid streaks hurt people* — and what they built instead.

---

## 1. TL;DR

1. **Even the streak company de-fangs streaks.** Duolingo separated the daily goal from the streak so that *one lesson* extends it, and removed the goal as a barrier to habit; the change raised Day-14 retention 3.3%, DAU 1%, and the share of daily learners on a streak 10.5% (new learners +19%). [3]
2. **Duolingo explicitly designs against streak loss** with **Streak Freeze** (pause one day; equip up to two; more freezes *increased* daily active learners +0.38%) and **Streak Repair** (buy back a lost streak). The company's own blog names loss aversion as the mechanism it is exploiting — and names the demotivation risk when a streak breaks. [2]
3. **"Slack" beats rigid rules.** Duolingo cites a University of Pennsylvania/UCLA study showing that giving people a little leeway is *more* motivating than a rigid rule. [2][7]
4. **A gradient score can replace a brittle chain.** Loop Habit Tracker's "habit score" makes "every repetition … stronger and every missed day … weaker," and explicitly says "a few missed days after a long streak … will not completely destroy your progress, unlike many other don't-break-the-chain apps." [9]
5. **Flexible schedules prevent most "misses" from existing.** Streaks (iOS) lets you set a task for specific days ("gym 3 days/week") "so you don't break your streak"; Loop supports 3×/week and every-other-day schedules. [8][9]
6. **Let people deliberately rest.** Habitica ships a **Bad Day Mode** and a **Rest in the Inn** concept; on a bad day you take no damage if you skip. Its own guidance: "it's sometimes better to rest than to do everything." [11]
7. **Make protection pre-emptive and free.** Apple lets you **pause Activity rings for up to 90 days without breaking your award streak**, and customize ring goals by day of week. [17]
8. **Milestones should be permanent once earned.** Habitica's 21-day streak badge can never be lost, even if the streak breaks or the task is deleted. [10]
9. **Completion needs a moment, not a scoreboard.** Duolingo's streak-extension and milestone animations increased 7-day retention for brand-new learners by 1.7% — a tiny visual reward produced a measurable habit effect. [2][4]
10. **Growth metaphors reframe misses as absence, not failure.** Forest's dead trees "stay in your forest as an honest record of the journey, not a verdict"; the product promises "no shame, no preaching … a soft reset when you're not." [12]
11. **A companion beats a judge.** Finch pairs streaks and mini-goals with a pet ("birb") that grows with you: "self-care feels less lonely and a lot more fun." [13][14]
12. **Ritual and reflection carry engagement where scores shouldn't.** Sunsama's brand is "Start Calm. Stay Focused. End Confident," with a 5 PM **Daily Shutdown** and automatic tracking of "daily wins." [26]
13. **Penalty economies are the anti-pattern.** Todoist Karma *removes* points when tasks are 5+ days overdue, only restores a broken streak 3 times (via support), and lets you reset to a default 50. [15] Beeminder charges your credit card when you cross the "Bright Red Line." [23]
14. **The psychological base points the same way as Jarvis.** Self-compassion is documented as "a more effective motivator than harsh self-criticism," and self-compassionate people are *less* likely to "give up after failing on important tasks"; Breines & Chen (2012) is literally titled *Self-Compassion Increases Self-Improvement Motivation*. [30][32]
15. **Habit formation is gradual and forgiving of single misses** (Lally et al. 2010: automaticity develops over a median of ~66 days, with wide variation, and missing one opportunity did not materially derail the process). [29]

---

## 2. Anti-patterns (what makes gamification feel punishing or manipulative)

| Anti-pattern | What it is | Primary evidence |
|---|---|---|
| **Zero-sum streak reset** | A single missed day wipes an accumulated number, turning one lapse into total loss. | Streaks (iOS) states the rule plainly: "Don't break the chain, or your streak will reset to zero days." [8] Habitica resets a Daily streak "to zero" when it is not complete when cron runs. [10] |
| **Punishment economies / financial stakes** | Progress is removed, or real money is charged, for lapses. | Todoist: "You lose Karma points when you have tasks that are five or more days overdue." [15] Beeminder: "If you cross the line, we charge your payment method!" [23] |
| **The "what the hell effect"** | After one perceived failure, people abandon the goal entirely ("I've blown it, so why bother"), often triggered by all-or-nothing framing. | Documented in restraint/dieting research (Polivy & Herman's restraint theory; the "abstinence-violation effect"). [34] **[synthesis]** The mapping to streak UIs — where a broken streak becomes permission to stop — is my synthesis, consistent with Duolingo's own warning that losing a day "can have the opposite effect, and actually feel quite *de*motivating." [2] |
| **Big daily goals as a gate** | Requiring a high threshold to "count" reduces habit formation. | Duolingo found learners with the highest daily goal were *least* likely to be on a streak; separating the goal from the streak fixed it. [3] |
| **Loss-framed reminders** | Messages centered on what you're about to lose (streak death, league demotion) rather than what you're building. | Duolingo's vacation guidance leans on "don't lose your streak" and "getting kicked down a league 😭," and the streak blog openly names "loss aversion" as the lever. [2][5] |
| **Currency, levels, and status as the goal** | Engagement is bought with points/levels rather than meaning. | Todoist Karma runs Beginner → Novice → … → "Enlightened," with a "mystery theme" unlock. [15] Community critique on r/todoist argues Karma serves retention more than users. [16] **[secondary]** |
| **Punitive absence color** | Showing missed days in red/amber so the calendar "shames" you. | Jarvis's own design system bans this: "Absences are gentle … never amber or red." [1] Forest reframes decay as a record rather than a verdict. [12] |
| **Guilt-based nudges / hustle language** | "Crush your goals," "you're ruining your streak." | Forest markets the opposite as a differentiator: "No shame, no preaching, no 'crush your goals.' Just encouragement when you're close — a soft reset when you're not." [12] Jarvis bans "moralizing, catastrophizing, generic productivity-coach guilt." [1] |
| **Rigid, unforgiving cadence** | Daily-only schedules make normal life look like failure. | Streaks and Loop both add weekly/multi-day schedules precisely to avoid this. [8][9] Apple added per-weekday ring goals and a 90-day pause. [17] |

---

## 3. Pattern catalog

Citations are numbered to the source list in §6.

### 3.1 Forgiving streaks: freeze, pause, grace, repair, gradient

| Pattern | What it is | Product(s) | Exact mechanic | How misses are handled | Citation |
|---|---|---|---|---|---|
| **Streak Freeze** | Pre-purchased "pause" that protects a streak for one missed day. | Duolingo | "A streak freeze lets you maintain your streak when you forget to practice for a day… must be purchased **in advance**." Free apps store **2 Freezes**; more can be bought with gems; learners can now **equip up to two at a time**. Adding the second freeze *increased* daily active learners **+0.38%** (vs. fears it would encourage days off). | A missed day consumes a freeze instead of resetting; you must restock. | [2][5][6] |
| **Streak Repair** | Buy back a streak that was already lost. | Duolingo | "If you forget to purchase a streak freeze and you lose your streak, no worries! You can also purchase a **streak repair** with gems." | The loss is reversible for a cost. | [6] |
| **Vacation / pause mode** | Declare a period where goals/streaks are suspended. | Todoist; Apple | Todoist: "Turn Vacation mode on … Your Karma and streaks remain intact, even when you don't achieve your daily or weekly goals"; also "select days of the week when you'd like to take a break." Apple: "pause your Activity rings for **up to 90 days without breaking your award streak** — and resume at any time." | Misses during the declared window don't count. | [15][17] |
| **Days off / flexible cadence** | The schedule itself excludes days you never intended to show up. | Streaks; Loop; Apple | Streaks: set tasks "so you don't break your streak" (e.g., gym 3 days/week, call parents every Wednesday). Loop: "3 times per week or every other day." Apple: customize ring goals by weekday. | A non-scheduled day is not a miss. | [8][9][17] |
| **Gradient "habit score" instead of binary chain** | A strength value that rises with repetitions and decays gradually rather than resetting. | Loop Habit Tracker | "Every repetition makes your habit stronger and every missed day makes it weaker. **A few missed days after a long streak … will not completely destroy your progress**, unlike many other don't-break-the-chain apps." | Misses weaken, not erase. | [9] |
| **In-game protection skills** | Temporary abilities that shield streaks. | Habitica | Mage "Chilling Frost … prevents all incomplete Dailies from losing their streak values for one day. The skill does not prevent damage, however." Rogue "Stealth … prevent[s] a certain number of incomplete, non-challenge Dailies from losing their streaks *and* avoid[s] the associated damage." | Consumable/cooldown protection. | [10] |
| **Manual streak repair** | User-facing editor to restore a streak. | Habitica | Adjust the streak counter under Advanced Settings — motivated by real cases: "Perhaps you had a Daily you did consistently before you started using Habitica." | Self-service correction. | [10] |
| **Bad Day Mode** | A one-press "today doesn't count" state for illness/emergency. | Habitica | A custom script that "fully heals you, buffs your CON to 9999, and Stealths all your Dailies so you take no damage if you miss them today. It wears off tomorrow." | The whole day is exempted. | [11] |
| **Rest periods** | Planning recovery after hard pushes, like athletes. | Habitica | "Athletes plan for recovery time after a major challenge, and you might need the same thing … a rest day, temporarily disabling some Dailies, or taking time between quests." | Rest is expected, not deviant. | [11] |
| **Postpone without penalty** | Push work forward deliberately. | Todoist | "Postpone tasks you can't work on just yet. This reduces pressure." | Rescheduling is a first-class, encouraged action. | [15] |
| **Bounded repair (cautionary)** | Repair exists but is rationed and manual. | Todoist | "We can restore your streak **up to three times per account** … only the most recently broken streak." | Limited, support-mediated. | [15] |

**Transfer note [synthesis]:** the transferable core is *"a missed day should reduce momentum, never zero it, and protection should be free, pre-emptive, and unremarkable."* Todoist's rationed, support-gated repair is the pattern to avoid; Apple's 90-day unpenalized pause and Duolingo's equip-two-freezes are the pattern to copy.

---

### 3.2 Completion feedback, celebration, and acknowledgment

| Pattern | What it is | Product(s) | Exact mechanic | How misses are handled | Citation |
|---|---|---|---|---|---|
| **Marking a slot produces a satisfying completion moment** | A short, positive animation/confirmation on task completion. | Duolingo; Sunsama | Duolingo invested in animators "to make the act of extending your streak feel as satisfying as possible"; the post-extension animation raised 7-day retention for new learners **+1.7%**. Sunsama "Automatically track[s] your daily wins, record[s] your progress, and finish[es] the day feeling calm and accomplished." | N/A — this is the reward loop. | [2][26] |
| **Milestone celebration, not constant fireworks** | Extra-special treatment on notable numbers only. | Duolingo | Milestones at "one week, one month, 100 day, or one year and beyond"; Duo physically transforms into a phoenix ("treated milestones like 'power ups' in a video game"); share cards for social bragging. | Only milestones are loud; ordinary days stay calm. | [4] |
| **Ritualized end-of-day acknowledgment** | A scheduled closing moment that makes effort visible. | Sunsama | Brand promise "Start Calm. Stay Focused. **End Confident**"; a **Daily Shutdown** ("5 PM Daily shutdown — Wrap up your day"); "End work on time, without guilt." | The day closes regardless of perfection. | [26] |
| **Completion as an archive, not a streak** | Finished items move to a quiet record. | Things 3 | Today and This Evening lists; projects use "Progress Pies"; you can "archive your heading and all of its to-dos for future reference." | Nothing is lost, nothing is scolded. | [27] |
| **Achievement badges that persist** | Earned status is permanent. | Habitica; GitHub | Habitica: a **21-day** streak achievement that "can stack" (another at 42, 63…), permanently raises drop chance, and "You do **not** lose Streak Achievement badge(s) … even if you … eventually lose the streak." GitHub surfaces Achievements on the profile. | Earned recognition is never revoked. | [10][24] |
| **Levels as gentle status (cautionary)** | Long-horizon progression that can drift into a treadmill. | Todoist; Habitica | Todoist Karma levels 0–50,000+ ("Beginner" → "Enlightened"), with "the higher the Karma level … the more challenging it becomes to earn points." Habitica adds XP, gold, drops, pets, mounts. | Can become point-chasing; see anti-patterns. | [10][15] |

---

### 3.3 Progress visualization that only accumulates

| Pattern | What it is | Product(s) | Exact mechanic | How misses are handled | Citation |
|---|---|---|---|---|---|
| **Contribution heatmap** | A year-at-a-glance grid of activity. | GitHub | "Your contributions calendar shows a visual overview of your contribution activity"; contributions timestamped in UTC; timeline highlights "important moments, like … your first pull request." | Empty squares are simply empty — no red, no negative total. | [24][25] |
| **"Filled = any log" day grid** | Days with any activity are marked filled. | Jarvis (already designed) | "Days with any log = filled. No streak language; call it 'consistency'." "You logged sleep 5 of 7 days is data." | "No red days. Sunday off is a design choice, not an absence." | [1] |
| **Rings / bars as fill state** | A container visibly fills toward a daily target. | Apple Fitness; Jarvis | Apple's three Move/Exercise/Stand rings are the canonical "close your rings" loop, with per-weekday goals and a Monday summary of the previous week plus suggested goals. Jarvis's `ProgressBar` (2–3px, gold fill on pale gold track) is reserved for detail views. | Apple added pausing and per-day goals so a missed day isn't punished. | [1][17][18] |
| **Gradient trend / momentum ribbon** | Shows effort velocity over weeks rather than a single number. | Jarvis; Loop | Jarvis Goal cards read "worked on this 3 days this week" and Progress shows a 4-week "effort ribbon"; no "% complete." Loop shows "Detailed graphs and statistics … how your habits improved over time." | Trend tolerates dips without a reset. | [1][9] |
| **Growth visuals that accumulate** | A garden/forest/pet that grows across sessions. | Forest; Finch; Habitica | Forest: "your focus sessions grow into a diverse, vibrant forest — a visible record of every minute you chose depth over distraction." Finch: the birb "grows as you grow." | Reframed as record, not verdict (see below). | [12][13][14] |
| **Time actually spent vs. planned** | Reflection on real effort, not completion. | Sunsama | "See where your time actually went" — a bar chart of logged hours by category across the week. | Data to learn from, not a grade. | [26] |

---

### 3.4 Growth and companion metaphors (the warmest pattern family)

| Pattern | What it is | Product(s) | Exact mechanic | How misses are handled | Citation |
|---|---|---|---|---|---|
| **Loss framed as an honest record, not a verdict** | Failure states stay visible but are not shamed. | Forest | Dead trees "stay in your forest as an honest record of the journey, not a verdict. Forest doesn't hide failed sessions or shame you for them — what matters is the forest you grow over time." | Withering is acknowledged, then de-emphasized. | [12] |
| **A companion that grows with you** | Emotional bond to a character replaces a score. | Finch | "Your birb — a customizable, lovable companion who grows as you grow… The stronger your habits, the stronger your bond becomes." Finch promises to be "a gentle, encouraging companion" using "streaks, gentle reminders, and mini-goals." | The emotional relationship absorbs bad days. | [13][14] |
| **Immediate, visible, concrete feedback** | Effort made tangible in the moment. | Forest | "Visible progress, immediate feedback, and shorter structured sessions make effort feel more concrete," framed as ADHD-friendly. | Reduces the delayed-reward problem that causes drop-off. | [12] |
| **Real-world impact** | Progress accrues to a cause beyond the self. | Forest | Focus coins fund real trees via Trees for the Future: "over 2 million real trees." | Adds meaning that outlasts any single session. | [12] |
| **Gameful identity & strengths** | Narrative framing of the user as a hero building strengths. | SuperBetter | "Live Gamefully" 7 rules: challenge mindset, go for an epic win, seek quests, battle bad guys, collect power-ups, recruit allies, adopt a secret identity. SuperBetter's own site lists RCTs showing reductions in depression/anxiety. | Bad days are "bad guys" to battle, not personal failure. | [21][22][35] |

---

### 3.5 Ritual, planning, and reflection scaffolding

| Pattern | What it is | Product(s) | Exact mechanic | How misses are handled | Citation |
|---|---|---|---|---|---|
| **Guided daily planning ritual** | A structured start to the day that sets intention. | Sunsama | "Plan your day with intention by aligning your goals, prioritizing tasks, and setting a realistic workload." | Realistic load setting prevents over-scheduling. | [26] |
| **Daily shutdown ritual** | A structured close that captures wins. | Sunsama | Notification card "5 PM Daily shutdown — Wrap up your day"; daily highlights and AI summaries. | Closes the day regardless. | [26] |
| **Weekly objectives** | A small set of weekly goals above the daily list. | Sunsama; Todoist | Sunsama "Set and track weekly goals to focus on what truly matters"; Todoist lets you set daily *or* weekly task goals and counts streaks against either. | Weekly framing absorbs single bad days. | [15][26] |
| **Weekly reflection summary with permission to be quiet** | A generated narrative of the week. | Jarvis (already designed) | Weekly Summary has narrative + "Wins … (no 'achievements' language). If the user had a sparse week, this section is replaced by **'Quiet week — that's allowed too.'** No fabricated wins." | Sparse weeks are named gently, not scored. | [1] |
| **Reflective prompts** | A rotating question rather than a metric. | Jarvis; Sunsama | Jarvis `week_question` widget rotates Sunday; Sunsama publishes weekly "meditations." | No performance pressure. | [1][26] |
| **Milestone notifications that suggest, don't scold** | Periodic check-ins with suggestions. | Apple | "Every Monday, you're notified about the previous week's achievements, and you can adjust your goals for the next week. Your Apple Watch **suggests goals based on your previous performance**." | Adjusting goals is normalized. | [17] |

---

### 3.6 Social / relational loops

Jarvis is single-user, so most of this family is **not directly transferable**; it is recorded for completeness and for the one-person analog (Jarvis-as-companion).

| Pattern | What it is | Product(s) | Exact mechanic | How misses are handled | Citation |
|---|---|---|---|---|---|
| **Kudos** | Lightweight peer affirmation on an activity. | Strava | Support surface documents Segments/achievements; kudos are a core social loop. *(Kudos mechanics themselves were not verified from a first-party page in this pass.)* | Social support buffers bad days. | [19][20] |
| **Segments / leaderboards** | Standardized comparisons on a route or task. | Strava | "Portions of roads or trails created by members where athletes can compare times"; KOM/QOM/CR for fastest; subscription to compare against others; "Segment Achievement Awards." | Ranking can motivate or demoralize (double-edged). | [19][20] |
| **Cooperative stakes** | A shared object that everyone protects. | Forest | "Plant Together … everyone plants the same tree during a synchronized session… **if one person gives up, everyone's tree dies.** It's cooperative accountability." | Peer pressure is turned into shared purpose. | [12] |
| **Parties / guilds** | Group accountability in an RPG. | Habitica | Parties and guilds for accountability and advice; the Burnout page recommends community as an antidote to burnout. | Connection reduces dropout. | [11] |
| **Friend streaks** | A streak tied to a relationship. | Duolingo | *(Referenced in third-party deconstructions; not verified first-party in this pass.)* **[speculative]** | — | [2] |

---

## 4. Evidence on habit formation & motivation

**Habit formation is slow, variable, and tolerant of single misses.**
Lally, van Jaarsveld, Potts & Wardle (2010), *How are habits formed: Modelling habit formation in the real world* (European Journal of Social Psychology), is the standard citation for the ~66-day median and for the finding that missing one opportunity did not materially affect habit formation. [29] Context repetition is the active ingredient: repeating an action in the same context makes it feel automatic (cited by Duolingo). [2]

**Behaviour happens only when Motivation, Ability and a Prompt converge.**
The Fogg Behavior Model (Stanford Behavior Design Lab): "three elements must converge at the same moment for a behavior to occur: Motivation, Ability, and a Prompt. When a behavior does not occur, at least one of those three elements is missing." Motivation and Ability "can be traded off." [28] Practical implication for Jarvis: reduce the ability cost of marking a slot (one gesture) and place a prompt at the moment it's relevant, rather than increasing motivational pressure.

**Loss aversion is real — and it is the lever streak products pull.**
Kahneman's prospect theory work (2002 economics Nobel) established that people weigh losses more heavily than equivalent gains; the Nobel summary credits him with prospect theory and notes his framing that "reacting to threats helped us to survive." [33] Duolingo's own blog is explicit: once the novelty of extending a streak fades, "we tap into 'loss aversion' … you'll be reminded to complete a lesson so as not to lose your hard-earned progress." [2] Duolingo also documents the downside: losing a day "can have the opposite effect, and actually feel quite *de*motivating," which is exactly why it built freeze/repair. [2]

**Slack, not rigidity, sustains pursuit.**
Duolingo cites "A study from University of Pennsylvania and UCLA" showing "offering people a little 'slack' as they pursue their goals can actually be more motivating than having a rigid set of rules." [2][7] Apple's 90-day ring pause, Todoist's vacation mode and days-off, and Habitica's rest periods are all product expressions of this finding. [15][17][11]

**Self-compassion outperforms self-criticism — including on follow-through.**
Kristin Neff's summary of the research: self-compassion "is a more effective motivator than harsh self-criticism"; the field's "number one block" is the fear it will make us complacent, but "research shows that self-compassion engenders a learning and growth orientation that improves performance." Self-compassionate people are **less** likely to "procrastinate or give up after failing on important tasks," and practices aim to "motivate yourself with encouragement rather than criticism." [30] Breines & Chen (2012), *Self-Compassion Increases Self-Improvement Motivation*, is the direct experimental citation for the counter-intuitive claim that kindness after failure increases motivation to improve. [32] Neff (2023), *Self-Compassion: Theory, Method, Research, and Intervention* (Annual Review of Psychology), is the current review. [31]

**The "what-the-hell effect" is the failure mode streaks risk.**
Restraint research documents all-or-nothing collapse after a perceived violation (Polivy & Herman's restraint theory; the related "abstinence-violation effect"). [34] **[synthesis]** The specific claim that a broken streak UI *causes* the what-the-hell effect is not directly evidenced by these sources; it is consistent with Duolingo's own observation about broken-streak demotivation [2] and with Neff's finding that self-criticism after failure predicts giving up [30]. This is a plausible design risk, not a proven causal chain.

**Variable reward / intermittent reinforcement.** **[synthesis]** Consumer gamification commonly invokes Skinner-style variable rewards and Nir Eyal's "Hooked" model (trigger → action → variable reward → investment). I did not verify a first-party primary source for this in this pass, and it is the mechanism most associated with manipulative designs. Treat it as a caution, not a recommendation: Forest's "Focus Challenge" and Habitica's loot drops are examples of variable reward already in market. [10][12]

**What the products themselves claim works (first-party metrics).**
- Duolingo streak separation: +3.3% D14 retention, +1% DAU, +10.5% daily learners on a streak; +19% for new learners. [3]
- Duolingo milestone animation: +1.7% 7-day retention for new learners. [2]
- Duolingo two-freeze change: +0.38% relative daily active learners. [2]
- Duolingo 7-day streak correlation: learners reaching 7 days are "2.4 times more likely to continue using Duolingo the next day" and "3.6 times more likely to complete their course." [2][3] (Note: these are correlational, not causal.)
- SuperBetter: first author's site lists RCTs and meta-analyses finding significant reductions in depression/anxiety. [22][35]

---

## 5. Transferable recommendations for Jarvis

Each item is tagged **[strong evidence]**, **[pattern]**, or **[speculative]**, with an implementation weight of **cheap / medium / heavy**. All are designed to pass Jarvis's design-system bans (no red/amber absences, no green success, no streak language on Today, no hover micro-interactions that wink at gamification). [1]

**R1. Make completion a filled, warm state — not a score.**
Marking a planner slot done turns it a soft `accent-gold` fill with a tick, and the copy acknowledges effort in Jarvis's witness voice (e.g., "Done — that counts."). This is the completion-feedback loop, in the palette Jarvis already has. **[strong evidence]** — Fogg's Prompt→Action→success feedback, plus Duolingo's measurable retention from a completion animation. **Cheap.**
Sources: [1][2][28]

**R2. Use "days shown up," never a displayed streak, on Today.**
Express momentum as effort over a window: "You showed up 4 of the last 5 days" / "worked on this 3 days this week." This is Jarvis's existing pattern and mirrors Duolingo's decision to separate the *goal* from the *streak* and Loop's effort-based framing. **[strong evidence]** **Cheap** (copy + a count query).
Sources: [1][3][9]

**R3. Replace the reset with a gradient "momentum" value.**
If a consistency number is shown at all (Progress page only), let it decay gradually rather than reset — Loop's habit-score model. A missed day lowers momentum; it never zeroes it. **[strong evidence]** **Medium** (needs a decay function and tests).
Sources: [9]

**R4. Build forgiveness in from day one: free grace days and a "pause."**
Give each recurring expectation a small number of automatic grace days per period, plus a user-initiated pause (sickness/travel) that suspends counting without penalty — Apple's 90-day pause and Duolingo's pre-emptive freezes, but *unlimited and free* rather than gem-gated or support-gated. **[strong evidence]** **Medium.**
Sources: [2][5][6][15][17]

**R5. On a missed day, show quiet absence, never a loss.**
A skipped slot renders as a quiet unfilled outline (Jarvis's "absences are gentle" rule); no red, no "streak broken," no counter that "went down." This is the single most important safeguard against the what-the-hell effect. **[strong evidence]** (design principle) / **[synthesis]** (causal claim). **Cheap.**
Sources: [1][2][30][34]

**R6. Let people declare a rest day in one tap.**
A "light day / rest day" toggle marks today as intentionally restorative so unfilled slots aren't treated as misses — Habitica's Bad Day Mode, productized warmly instead of as a script. Pair with a line like "Rest counts too." **[pattern]** **Medium.**
Sources: [11]

**R7. Milestone moments, permanent and rare.**
Celebrate meaningful thresholds (first full week, 10th, 25th, 100th completion for a slot/goal) with a slightly richer Fraunces line or a gentle animation, and never revoke the acknowledgment if a later week is quiet — Habitica's badges that can't be lost. **[pattern]** **Medium.**
Sources: [4][10]

**R8. Add a weekly effort reflection, with explicit permission for quiet weeks.**
A short Sunday note on where effort actually went (Sunsama-style "daily wins"/"time actually went" + Jarvis's existing Weekly Summary, including "Quiet week — that's allowed too"). This trades scoreboard anxiety for meaning-making. **[strong evidence]** (self-compassion + reflection) / **[pattern]** (format). **Medium.**
Sources: [1][26][30]

**R9. Let the archive only grow.**
A completion history (calendar/heatmap) where filled days accumulate and unfilled days are just empty — never red, never "you failed," never a reset. GitHub's contribution graph is the neutral model; Jarvis's "days with any log = filled" is the tone. **[strong evidence]** **Medium.**
Sources: [1][24]

**R10. Keep the celebratory motion tiny and rare.**
Because Jarvis explicitly bans gamified micro-interactions, confine delight to a single 120ms ease-out gold fill on completion and reserve any larger moment for rare milestones. Duolingo's 1.7% retention came from *one* well-timed animation, not constant confetti. **[pattern]** **Cheap.**
Sources: [1][2][4]

**R11. Express progress through a living metaphor, not a ledger (optional, later).**
If Jarvis ever needs a growth visual, use accumulation with no decay-to-death: a shelf of "days tended," a growing garden, etc., in the "honest record, not a verdict" spirit of Forest. Do **not** copy withering trees or a pet that can be neglected. **[pattern]** / **[synthesis]** **Heavy.**
Sources: [12][13]

**R12. Ban the punishment economy outright.**
No point loss for overdue items, no rationed streak repair, no currency that makes support a gatekeeper — i.e., deliberately the inverse of Todoist Karma and Beeminder. If a number is removed, it should only ever be a quiet recalculation of momentum, never a visible penalty. **[strong evidence]** (self-compassion vs. punishment) **Cheap** (constraint on design).
Sources: [15][23][30][32]

**R13. Let Jarvis witness completion in the companion rail.**
Extend the rail's "I notice" voice to completions ("I noticed you finished the morning writing block twice this week."). Finch's bond model, reframed without a pet and without streak pressure. **[pattern]** **Medium.**
Sources: [1][13][14]

**R14. Offer a "repair" that is free and unlimited — and hard to notice.**
If a consistency marker ever breaks, allow a frictionless restore (like Todoist's streak restore, but without the 3-time cap or support ticket). Better still, design so repair is never needed (R4/R5). **[pattern]** **Cheap.**
Sources: [6][15]

**Sequencing suggestion [synthesis]:** ship R1, R2, R5, R10, R12 first — they are cheap, high-signal, and all directly aligned with the existing design principles. R3, R4, R6, R8, R9, R11, R13 come next once the slot-completion data model can support them.

---

## 6. Sources

Primary sources are marked ★. Numbers match inline citations.

1.  ★ Jarvis UI Design System spec — `docs/product/specs/2026-04-29-ui-design-system.md` (internal; product principles §1.1 witness framing, §4.2 streak widget, §9 Progress, §10 Weekly Summary, §2.6 motion).
2.  ★ Duolingo Blog — "The habit-building research behind your Duolingo streak" — https://blog.duolingo.com/how-duolingo-streak-builds-habit/
3.  ★ Duolingo Blog — "Improving the streak: Forming habits one lesson at a time" — https://blog.duolingo.com/improving-the-streak/
4.  ★ Duolingo Blog — "You're on fire! Or, how we brought the streak milestone to life" — https://blog.duolingo.com/streak-milestone-design-animation/
5.  ★ Duolingo Blog — "Dear Duolingo: How can I keep my streak while on vacation?" — https://blog.duolingo.com/how-to-keep-your-streak-on-vacation/
6.  ★ Duolingo Help Center — "What is a streak?" — https://www.duolingo.com/help/what-is-a-streak
7.  Study cited by Duolingo on "slack" (University of Pennsylvania / UCLA) — https://www.sciencedirect.com/science/article/abs/pii/S0749597818304187 (accessed via Duolingo's citation [2])
8.  ★ Streaks (Crunchy Bagel) — product site — https://streaksapp.com/
9.  ★ Loop Habit Tracker — README/features (open source) — https://github.com/iSoron/uhabits
10. ★ Habitica Wiki — "Streaks" — https://habitica.fandom.com/wiki/Streaks
11. ★ Habitica Wiki — "Burnout" — https://habitica.fandom.com/wiki/Burnout
12. ★ Forest (Seekrtech) — product site + FAQ — https://www.forestapp.cc/
13. ★ Finch — product site — https://finchcare.com/
14. ★ Finch Help Center — "Our Approach to Self-Care" — https://help.finchcare.com/hc/en-us/articles/37935669335309-Our-Approach-to-Self-Care
15. ★ Todoist Help Center — "Introduction to Karma" — https://www.todoist.com/help/todoist/features/introduction-to-karma-OgWkWy
16. Todoist — Karma marketing page (secondary use; r/todoist critique as community commentary) — https://www.todoist.com/karma
17. ★ Apple Support — "Adjust your Activity ring goals on Apple Watch" — https://support.apple.com/guide/watch/adjust-your-activity-ring-goals-apd29b30023c/watchos
18. ★ Apple — "Apple Watch — Close Your Rings" — https://www.apple.com/watch/close-your-rings/
19. ★ Strava Help Center — "Strava Segments" — https://support.strava.com/hc/en-us/articles/216918167-Segments
20. ★ Strava Help Center — "Segment Achievement Awards" — https://support.strava.com/hc/articles/216917137
21. ★ SuperBetter — "How It Works" (Live Gamefully 7 rules) — https://www.superbetter.com/how-it-works
22. ★ SuperBetter — "The Science" (published studies) — https://www.superbetter.com/the-science
23. ★ Beeminder — product site (commitment device / "Bright Red Line") — https://www.beeminder.com/
24. ★ GitHub Docs — "Contributions on your profile" — https://docs.github.com/en/account-and-profile/concepts/contributions-on-your-profile
25. ★ GitHub Docs — "Viewing contributions on your profile" — https://docs.github.com/en/account-and-profile/how-tos/contribution-settings/viewing-contributions-on-your-profile
26. ★ Sunsama — product site (Start Calm / Stay Focused / End Confident; Daily Shutdown; time analytics) — https://www.sunsama.com/
27. ★ Cultured Code — Things 3 features (Today/This Evening, Progress Pies, archive) — https://culturedcode.com/things/features/
28. ★ Stanford Behavior Design Lab — "Fogg Behavior Model" — https://behaviordesign.stanford.edu/resources/fogg-behavior-model
29. ★ Lally, van Jaarsveld, Potts & Wardle (2010), *How are habits formed: Modelling habit formation in the real world*, European Journal of Social Psychology — https://doi.org/10.1002/ejsp.674
30. ★ Kristin Neff — "What is Self-Compassion?" (elements, research summary, myths) — https://self-compassion.org/what-is-self-compassion/
31. ★ Neff, K. D. (2023), "Self-Compassion: Theory, Method, Research, and Intervention," Annual Review of Psychology — https://self-compassion.org/wp-content/uploads/2023/01/Neff-2023.pdf
32. ★ Breines, J. G., & Chen, S. (2012), *Self-Compassion Increases Self-Improvement Motivation*, Personality and Social Psychology Bulletin — https://doi.org/10.1177/0146167212445599
33. ★ Nobel Prize — Daniel Kahneman facts (prospect theory; loss/threat framing) — https://www.nobelprize.org/prizes/economic-sciences/2002/kahneman/facts/
34. Polivy, J., & Herman, C. P. (1985), "Dieting and binging: A causal analysis," American Psychologist (restraint theory; basis for the "what-the-hell"/abstinence-violation effect) — https://doi.org/10.1037/0003-066X.40.2.193
35. ★ SuperBetter RCT at University of Pennsylvania (Randomized Controlled Trial, depression/anxiety) — https://www.liebertpub.com/doi/abs/10.1089/g4h.2014.0046

Additional first-party material reviewed but not cited for specific claims: Duolingo, "Improving Duolingo one experiment at a time" — https://blog.duolingo.com/improving-duolingo-one-experiment-at-a-time/ ; Finch Help Center — "Our Mission" — https://help.finchcare.com/hc/en-us/articles/37935610353293-Our-Mission ; Habitica in-depth FAQ — https://habitica.fandom.com/wiki/FAQ.

**Source count: 35 numbered sources, of which 31 are first-party/primary (product docs, help centers, own blogs, research pages, or journal DOIs).** Two claims could not be verified against a first-party page in this pass and are labelled accordingly: Strava kudos mechanics [19][20] and Duolingo "Friend Streaks" [2].

---

## 7. Gaps / what I could not verify

- **Fitbit badges** and **Peloton badges** were requested but their first-party help pages were not retrievable in this pass (Fitbit now redirects most marketing pages to the Google Store; Peloton support returned 401). They are therefore **not** cited as mechanics here rather than described from memory.
- **Strava kudos** and **Local Legend** were referenced by other support pages but I did not retrieve their own first-party articles.
- **"Don't break the chain" (Seinfeld method)** is folk-origin and has no authoritative first-party source; it appears here only via products that implement it [8].
- The exact numeric findings of Lally et al. 2010 (e.g., the ~66-day median) are widely reported from the paper but the publisher served a 403 to this session; the DOI is cited and the claim is presented at the level the paper is standardly credited with. **[synthesis]** flag applies to any precision beyond "gradual automaticity, wide variation, tolerant of single misses."
