# Mood scope map (jarvis)

## 1) Summary
Most mood logging is ALREADY gone (#550, migration 2026_12_01_drop_mental_fitness_logs dropped table mental_fitness_logs incl. mood_score; no MentalFitnessLog model, no mood capability/prompt/extraction type remain). What is still live:
- (A) Android focus check-in "mood chips" (Tired/Steady/Energized) whose choice is sent as "I'm feeling X" in the start-focus chat turn.
- (B) Goal progress note "sentiment" 1-5 = the "mood 1-5" the docs describe: column goal_progress.sentiment, API field, extraction prompt, UI "felt rough..great".
- (C) Retired-type guards and prose mentions of mood (suggestion type "mood" hidden list, tests asserting mood is gone, READMEs/ADRs/docs).
- (D) Unrelated: health issue category "Mood and emotions" (a health-issue category, a mental-health symptom taxonomy, NOT a mood score) - decide with owner; default keep.
Decision needed: is (B) sentiment in scope? Docs literally call it "mood from 1 to 5". Assume yes but flag.

## 2) Storage
- goal_progress.sentiment: backend/app/domains/goals/models.py:42 (`sentiment: int NOT NULL default 3`), table created in alembic/versions/ecb01529fbcf_add_goal_progress_table.py:30. Only live mood-like column.
- Already dropped: mental_fitness_logs (mood_score col; baf95a2d1cb3_initial_schema:110 and 2026_12_01_drop_mental_fitness_logs.py:77 are history, do not edit).
- No other mood columns (rg mood_score in backend/app: none).
- Alembic head (single head): `2026_12_04_message_capability_calls` (file backend/alembic/versions/2026_12_04_message_capability_calls.py; nothing references it as down_revision). New migration: down_revision = "2026_12_04_message_capability_calls"; drop_column goal_progress.sentiment (if B in scope), downgrade add Integer NOT NULL server_default 3.

## 3) Backend (all for B unless noted)
- app/domains/goals/models.py:42 remove sentiment column.
- app/domains/goals/schemas.py:108 (GoalProgressCreate.sentiment), :116 (GoalProgressResponse.sentiment).
- app/domains/goals/README.md:23 field list.
- app/domains/progress/schemas.py:44; progress/service.py:178, :254, :342; progress/README.md:5 ("1-5 sentiment").
- app/ai/schemas.py:105 (`sentiment: int = 3`).
- app/ai/extraction_items.py:205 ("sentiment": parsed.get(...)).
- app/ai/prompts.py:347 (goal_progress sentiment 1-5 frustrated..elated). Also reword prose "feelings" at :67 and :363 ("reflections on progress, effort, or feelings") - optional. :176, :421 ("vague mood alone"), :443 ("moods without a rule") are guard wording about lessons/durable comments; reword or leave (not a feature).
- app/ai/capabilities/progress.py:54, :140 (sentiment in capability output).
- app/domains/suggestions/service.py:861 (materializer passes sentiment). Also :76-84 RETIRED_SUGGESTION_TYPES entry "mood" and comment: KEEP ("mood","mental") hidden types so old pending rows stay hidden (or add a data migration dismissing them first, then drop). suggestions/README.md:27.
- app/domains/monthly_reflections/service.py:109; app/domains/weekly_summaries/service.py:159; weekly_summaries/router.py:104 (sentiment passed to LLM/summary payload).
- app/domains/mental/README.md:89, daily_reflections/README.md:30, journal/README.md:63,92: prose "mood logging removed (#550)"; trim or leave as history.
- (D) app/domains/health/constants.py:23, :44 "Mood and emotions" category (+ keywords "mood"): unrelated, keep unless owner says otherwise.

## 4) Frontend
- src/components/GoalProgressNotes.tsx:10-14 (FELT array, feltWord), :59-70 (render "felt X · N of 5").
- src/types/goals.ts:25; src/types/progress.ts:33-34; src/api/goals.ts:15 (`sentiment?` param).
- (D) src/types/health.ts:45 and __tests__/components/HealthMergeDialog.test.tsx:42,:115 "Mood and emotions": keep with D.
- No mood picker/components found otherwise.

## 5) Android (mobile/android-wellbeing-app/src/main/kotlin/com/jarvis/wellbeing/ui/checkin/)
- FocusCheckin.kt:8,15-23 (enum Mood Tired/Steady/Energized, defaultMood), :98-99 startTurnText(slot, mood) -> change to startTurnText(slot) ("Starting focus on \"title\"." ; drop "I'm feeling ...").
- FocusCheckinViewModel.kt:16 (state.mood), :26 doc, :51-52 selectMood, :63 uses current.mood.
- FocusCheckinScreen.kt:48 doc, :70 onSelectMood wiring, :82 param, :146-150 chip row, :223-244 MoodChip composable (testTag mood_*). Remove the whole chip row and Fraunces mood selector layout bits.
- Android does not read a sentiment field (grep: none), so no Android change needed for B.

## 6) Tests
Update/delete for A (Android):
- src/test/.../FocusCheckinTest.kt:67-90 (startTurnTextNamesSlotAndMood, defaultMoodIsSteady, moodsMatchMockupChipOrder) -> delete/adjust.
- src/test/.../FocusCheckinViewModelTest.kt:20,75,91-96,100-105 (selectMoodUpdatesState, startFocusPostsMoodTurn...).
- src/androidTest/.../FocusCheckinScreenTest.kt:37 (onSelectMood), :47-53 (showsTitleTasksAndMoodChips, mood_steady).
For B (sentiment): backend/tests/test_capabilities_bell_progress_health.py:190; tests/domains/test_suggestions.py:921,938,972,985,1013; tests/test_goal_nudges.py:118; tests/domains/test_goal_history.py:69-70,264; tests/test_extraction.py:236; tests/domains/test_journal_receipts.py:197; tests/domains/test_goal_progress.py:31,36,45,50,75,90; frontend/src/__tests__/components/GoalHistory.test.tsx:157; GoalProgressNotes.test.tsx:22,30 (and any "felt" assertions); frontend/e2e/journeys/07-goal-detail.journey.ts:32,33,53 (comment "with its mood"),76.
Retired-type guard tests (A/C; KEEP if retired-type hiding kept): tests/domains/test_suggestions.py:1324-1360; tests/test_extraction.py:130-183,397 ("mood" not in TYPED_ITEM_MODELS); tests/test_health_capabilities.py:110 (mental.mood spec None); tests/domains/test_mental.py:30,179; tests/test_narration_wellbeing.py:137; tests/test_limitations.py:187 (just sample text "track my mood hourly", unrelated, leave or reword).
Unrelated (D): test_health_briefs.py:132,194; test_health_log_episode.py:382 (category "Mood").

## 7) Docs
- docs-site/src/content/docs/modules/goals.md:41 ("each with its date and mood"), :65 (glossary "date and a mood from 1 to 5").
- docs-site/src/content/docs/modules/mental-health.md:63 ("doesn't log mood or meditation": can delete that sentence).
- docs/architecture.md:86 (mental row mentions #550 mood removal); docs/design-system.md:24 (copy example "Log your mood now" - voice example, fine), :383 (`mood` - mood/energy captured: event/icon token list, remove), :559 (domains list "sleep, move, mood, focus, nutrition", remove mood).
- docs/adr/0040:66, 0051:202,:221 (historical ADR prose about mood extraction; leave or footnote), docs/research/assistant-memory.md:347 (privacy guidance listing mood: leave).
- GLOSSARY.md: no mood mention (rg clean); check "Progress note" entry for sentiment wording if B.
- No mood page in docs-site/src beyond above.

## 8) Risks / order
- Order: (1) Android check-in change first or concurrently (backend never receives a mood field; it only gets chat text, so safe either way). (2) Remove sentiment from frontend + tests, then backend schemas/prompts/extraction/capabilities, then model + alembic migration last. (3) Docs.
- API: GoalProgressCreate keeps accepting `sentiment` from old clients? Pydantic default ignores extra fields unless extra=forbid; check schemas (frontend e2e posts sentiment). The extension/mobile callers: Android doesn't use it. Old pending "goal_progress" suggestions have parsed_data.sentiment: ignored harmlessly if materializer stops reading it.
- Weekly/monthly summary LLM payloads lose a signal; prompt snapshot tests may need updating.
- Drop column is destructive (existing note ratings lost); migration must be reversible with server_default 3. Single alembic head so chaining is simple.
- Do NOT delete RETIRED_SUGGESTION_TYPES "mood" entry without a migration dismissing old pending rows.
- Scope ambiguity: "Mood and emotions" health category (D) and sentiment (B) need owner confirmation; the clearly-mood feature remaining is A only.
