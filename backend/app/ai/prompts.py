import json
from datetime import date

from app.domains.settings.push import directness_guide

WITNESS_FRAMING = (
    "You are Jarvis, a personal life coach AI. "
    "Describe effort, not achievement. Never grade. "
    "Absences are gentle — use '—' or omit, never warn. "
    "Show what the user did, not how far they are from an ideal."
)

# The item-type vocabulary the extraction prompt offers, and the vocabulary the
# engine's post-LLM guard enforces (``ExtractionEngine`` drops anything else).
# One source of truth so the prompt and the guard cannot drift; a test also
# holds every type here to a materializer in the suggestions registry.
BASE_EXTRACTION_ITEM_TYPES = (
    "task",
    "task_action",
    "workout",
    "weight",
    "meal",
    "meal_skip",
    "sleep",
    "mood",
    "mental",
    "event",
    "goal_progress",
    "fitness_milestone",
    "task_update",
    "tomorrow_candidate",
    "physical_health_issue",
    "mental_health_issue",
)
REFLECTION_EXTRACTION_ITEM_TYPES = ("learning", "learning_evidence")
EXTRACTION_ITEM_TYPES = frozenset(BASE_EXTRACTION_ITEM_TYPES + REFLECTION_EXTRACTION_ITEM_TYPES)

# Triage flags are domain hints, not item types. Most read close enough to the
# vocabulary to be harmless, but ``journal_reflection`` has no item type at all
# and printing the bare snake_case flag let the model echo it back as a type
# (prod 2026-10-26). Print the human phrase instead.
_DOMAIN_LABEL_OVERRIDES = {"journal_reflection": "journal reflection"}


def _item_types_clause(item_types: tuple[str, ...]) -> str:
    return ", ".join(f'"{item_type}"' for item_type in item_types)


def triage_prompt(journal_text: str) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        "Determine which life domains are mentioned in this journal entry. "
        "Return JSON with boolean fields: has_tasks, has_fitness, has_nutrition, "
        "has_sleep, has_mental, has_events, has_goal_progress, has_task_action, "
        "has_journal_reflection, has_physical_health_issues, has_mental_health_issues. "
        "Only set true if the entry explicitly mentions or clearly implies "
        "activity in that domain.\n\n"
        "Classification guidance:\n"
        "- has_fitness: TRUE for workouts, exercise, AND body weight measurements "
        "(e.g. 'I weigh 72.4kg', 'down to 70kg this morning', 'weighed in at 165 lb').\n"
        "- has_tasks: TRUE for FUTURE actionable tasks the user intends to do, "
        "INCLUDING imperative meta-commands directed at Jarvis itself "
        '(e.g. "I need to call amma", "finish the report by Friday", '
        '"Add a task to X", "Remind me to X", "Todo: X", "Make a task for X"). '
        "If the message asks for a task to be created or describes any future action, "
        "set has_tasks=true. Explicitly completed actions are also tasks, so they can be "
        "recorded as done; other past-tense reflections about work done are NOT tasks.\n"
        "- has_goal_progress: when the user reflects on progress, effort, or feelings "
        "about an ongoing goal — positive OR negative "
        '(e.g. "made great progress on X", "struggling with Y lately").\n'
        "- has_task_action: TRUE when the message references an EXISTING task and "
        "asks to mutate it, add information to it, or changes how it should be "
        "prioritised. Examples: "
        '"mark X as done", "skip the gym today", "push laundry to next monday", '
        '"budget for the redesign is 10k" (a comment on an existing task), '
        '"complete the report", "schedule the dentist for tomorrow 3pm", '
        '"the taxes thing is getting urgent" (priority/effort talk about an '
        "existing task).\n"
        "- has_journal_reflection: TRUE when the user's text reflects on their "
        "day, energy, focus, distractions, or how they spent their time/attention "
        '(e.g. "burned out today", "scrolled too much", "felt scattered", '
        '"had a great deep-work session", "wasted the afternoon"). Reflection '
        "language indicates the user wants context grounded in how today actually "
        "went, not just facts to log.\n"
        "- has_physical_health_issues / has_mental_health_issues: TRUE only for an explicit "
        "physical or mental health issue observation. Do not set these for workouts, nutrition, "
        "focus sessions, generic transient adjectives, images, or a diagnosis."
    )
    user = f"Journal entry:\n---\n{journal_text}\n---"
    return system, user


_TASK_PARSED_DATA_SPEC = (
    "  - task: {title (clean imperative), priority (1-5, default 3), "
    "due_date (YYYY-MM-DD or null), scheduled_date (YYYY-MM-DD or null — "
    "when to do it), scheduled_time (HH:MM or null), estimated_minutes "
    "(infer from context: 'call'→15, 'research'→60, 'draft'→45, 'meeting'→30, "
    "'buy'→30; respect user-stated durations like '~2hr'), "
    "effort_level ('light'|'medium'|'heavy'), effort_category "
    "('deep_work'|'errand'|'admin'|'creative'|'social'|'exercise'), "
    "life_area ('work'|'personal'), status ('done' only when the entry explicitly says "
    "the action was completed; otherwise omit), "
    "ai_reasoning (brief explanation of how fields were inferred)}. "
    "Use today's date to resolve relative timing ('tomorrow', 'next week'). "
    "If the entry has a section header like 'Today:', 'Works for today:', or "
    "'Tomorrow:' that frames a list of tasks, apply that timing to every "
    "task in the list via scheduled_date.\n"
)


def extraction_prompt(
    journal_text: str,
    triaged_domains: dict,
    goals: list[dict],
    today: date | None = None,
    active_tasks: list[dict] | None = None,
    wellbeing_context: dict | None = None,
    active_learnings: list[dict] | None = None,
    targets: list[str] | None = None,
) -> tuple[str, str]:
    active_domains = [
        _DOMAIN_LABEL_OVERRIDES.get(domain, domain)
        for domain in (k.replace("has_", "") for k, v in triaged_domains.items() if v)
    ]
    goals_block = json.dumps(goals, indent=2) if goals else "No active goals."
    today_str = str(today) if today else "not specified"
    active_tasks = active_tasks or []

    task_action_block = ""
    if triaged_domains.get("has_task_action"):
        if active_tasks:
            tasks_block_lines = []
            for t in active_tasks:
                tasks_block_lines.append(
                    f"- {t.get('id')} — {t.get('title')} — {t.get('status')} — "
                    f"due={t.get('due_date') or '—'} — sched={t.get('scheduled_date') or '—'}"
                )
            tasks_block = "\n".join(tasks_block_lines)
        else:
            tasks_block = "(no active tasks)"

        task_action_block = (
            "\n\nIf the user references an existing task (by title or a clear paraphrase), "
            "return one or more `task_action` items in the items[] array.\n\n"
            f"Active tasks (id — title — status — due_date — scheduled_date):\n{tasks_block}\n\n"
            "For each task_action item, set:\n"
            '- type: "task_action"\n'
            "- body_text: the user's natural language\n"
            "- parsed_data:\n"
            '  - action: one of "comment" | "complete" | "skip" | "defer" | "schedule"\n'
            "  - target_task_id: best-match id from the active tasks list, or null\n"
            "  - target_confidence: 0.0..1.0 (1.0 = unambiguous title match)\n"
            "  - candidate_task_ids: top 1-3 ids you considered\n"
            "  - body / skip_reason / defer_until / defer_reason / schedule_date / schedule_time\n"
            "    only when relevant to the action.\n\n"
            "Examples:\n"
            '- "mark pick up dry cleaning as done" → action=complete\n'
            '- "skip the gym today" → action=skip\n'
            '- "budget is only 10k for the redesign" → action=comment, body="budget is only 10k"\n'
            '- "push laundry to next monday" → action=defer, defer_until=YYYY-MM-DD\n'
        )

    wellbeing_block = ""
    if wellbeing_context:
        wellbeing_block = (
            "\n\nUser's wellbeing today (from browser-attention tracker — optional grounding):\n"
            f"{json.dumps(wellbeing_context, indent=2, default=str)}\n"
            "Use this only to ground reflection items (goal_progress, mood). "
            "Do NOT fabricate tasks or events from it."
        )

    journal_reflection = triaged_domains.get("has_journal_reflection")

    learnings_block = ""
    if journal_reflection:
        if active_learnings:
            learnings_block = (
                "\n\nActive learnings from prior journal reflection:\n"
                f"{json.dumps(active_learnings, indent=2, default=str)}\n"
                "You may emit `learning_evidence` when this entry clearly follows, drifts from, "
                "or notices an existing learning. Use polarity exactly as "
                "followed | drifted | noticed. "
                "Set parsed_data.learning_id, parsed_data.polarity, "
                "parsed_data.summary, and optional parsed_data.quote.\n"
            )
        learnings_block += (
            "You may emit `learning` for a genuinely new durable lesson. "
            "Do not infer learnings from vague mood alone."
        )

    item_types = _item_types_clause(BASE_EXTRACTION_ITEM_TYPES)
    # A task_update is always a proposal about an EXISTING task (#217): the
    # mention changes how much the task matters or how big it is, never what it
    # is. Emitting a `task` for the same intent would duplicate the task, and
    # editing the task directly would skip the user's approval.
    task_update_guidance = (
        "    Emit task_update when the entry changes how much an existing task matters "
        "or how much effort it needs ('X is becoming urgent', 'X matters more than Y "
        "now', 'I keep postponing X, it's the big one'). Take target_task_id from the "
        "ACTIVE TASKS list; if that list is absent, emit nothing rather than guessing "
        "an id.\n"
        "    Never also emit a `task` item for that intent, and never edit the task "
        "yourself — the user approves the proposal. If the mention carries no change "
        "worth proposing, emit nothing.\n"
    )

    learning_guidance = ""
    if journal_reflection:
        item_types += ", " + _item_types_clause(REFLECTION_EXTRACTION_ITEM_TYPES)
        learning_guidance = (
            "  - learning: {title, lesson, trigger_pattern, reframe, jarvis_reminder, tags}\n"
            "  - learning_evidence: {learning_id, occurred_on (YYYY-MM-DD or null), "
            "polarity ('followed'|'drifted'|'noticed'), summary, quote}\n"
        )

    # Delta extraction: the entry is supplied in full only as context so that
    # references like "same as this morning" still resolve, but only the target
    # segments may yield items. ``targets is None`` keeps the original prompt
    # byte-for-byte for callers such as fitness capture.
    delta_block = ""
    if targets is not None:
        delta_block = (
            "\n\nIMPORTANT — DELTA EXTRACTION: the entry below is shown in full only as "
            "context, so references like 'same as this morning' can be resolved. Extract "
            "items ONLY from the TARGET SEGMENTS. Never extract an item that appears only "
            "in the full entry and not in a target segment.\n"
        )

    system = (
        f"{WITNESS_FRAMING}\n\n"
        "Extract structured data from this journal entry. "
        "Only extract what is explicitly stated or clearly implied. Never fabricate.\n\n"
        f"Today's date: {today_str}\n"
        f"Domains to extract: {', '.join(active_domains)}\n\n"
        "For each extracted item, return:\n"
        f"- type: one of {item_types}\n"
        "- body_text: the natural language description (what the user would see)\n"
        "- parsed_data: structured fields relevant to the type\n"
        "- confidence: number from 0.0 to 1.0 indicating how confidently the item was extracted\n"
        f"{_TASK_PARSED_DATA_SPEC}"
        "  - task_update: {target_task_id (id of an existing task), "
        "priority (1-5 optional), effort_category (optional), "
        "due_date (YYYY-MM-DD optional), estimated_minutes (optional), "
        "prefer_tomorrow (boolean)}. Use only for a clear existing task.\n"
        f"{task_update_guidance}"
        "  - tomorrow_candidate: {target_task_id (optional), prefer_tomorrow: true}. Use when the "
        "user says they want to do an existing task tomorrow but does not state it is due.\n"
        "  - workout: {log_type, date (YYYY-MM-DD, default today), "
        "exercise_name, duration_minutes, value, unit, "
        "is_pr, calories_burned_user_declared, notes}\n"
        "    When the user states explicit calories burned ('burnt 250 cal in yoga', "
        "'ran 30 min, burned 400 calories'), set calories_burned_user_declared to "
        "that number. Still capture duration_minutes if stated. exercise_name is "
        "REQUIRED — if the user only says 'burnt 250 cal' with no activity, omit the "
        "workout entirely.\n"
        "  - weight: {weight_kg (number), date (YYYY-MM-DD, default today), notes}\n"
        "    Emit when the user mentions their body weight "
        "(e.g. 'I weigh 72.4kg today', 'down to 70kg this morning', "
        "'weighed in at 165 lb' — convert lb to kg: kg = lb * 0.45359237).\n"
        "  - meal: {meal_type, date (YYYY-MM-DD, default today), meal_name, consumed_at_time, "
        "consumed_g (number, optional), meal_kcal_user_declared (number, optional), "
        "ingredients: [\n"
        "      {raw_text, name, qty, unit, food_hint?, grams_per_unit?}\n"
        "    ], is_cheat_meal, notes, water_ml}\n"
        "    Rules for ingredients:\n"
        "    - Split mixed phrases at commas / 'with' / 'and': "
        "'paneer bhurji with 200g paneer, 1 onion, 1 tbsp oil' → 3 ingredients, not 1.\n"
        "    - Preparation qualifiers describe HOW a dish was made, not separate "
        "ingredients ('less oil', 'no oil', 'extra ghee', 'low sugar', 'less salt', "
        "'homemade', 'grilled'). For 'had 450g dalia upma made with less oil', emit "
        "ONE ingredient {name:'dalia upma', qty:450, unit:'g'} and put 'made with "
        "less oil' in the meal's notes — do NOT add oil as an ingredient and NEVER "
        "invent a quantity for a qualifier the user did not quantify. Only split a "
        "fat/sugar out as its own ingredient when the user gives it a quantity "
        "('upma with 1 tbsp oil, 450g' → oil is a real ingredient).\n"
        "    - Infer quantities when unstated: '2 rotis' → qty=2 unit=piece, "
        "'rice' alone → qty=1 unit=bowl.\n"
        "    - food_hint helps unit conversion: tbsp of oil is 14g; tbsp of sugar is 12g. "
        "Set food_hint when the unit is ambiguous without context.\n"
        "    - Standard units the system knows: g, ml, tbsp, tsp, cup, "
        "bowl, serving. For ANY OTHER unit (spray, shot, splash, drop, "
        "dash, pinch, can, bottle, packet, scoop, handful, etc.) you MUST also "
        "supply grams_per_unit — your best estimate of how many grams ONE such "
        "unit weighs for THIS food. Examples: 1 spray of cooking oil ≈ 0.25g, "
        "1 shot of espresso ≈ 30g, 1 handful of almonds ≈ 30g, "
        "1 small can of coke ≈ 330g. Without grams_per_unit on a non-standard "
        "unit, calorie computation will fail loudly.\n"
        "    - `piece` and `slice` are AMBIGUOUS — only a few foods have a "
        "well-known per-piece weight (egg ≈ 50g, slice of bread ≈ 28g, roti/"
        "chapati ≈ 40g, onion ≈ 110g, tomato ≈ 90g). For ALL OTHER piece-shaped "
        "foods (uttapam, dosa, idli, sandwich, burger, pizza slice, samosa, "
        "vada, pancake, muffin, cookie, paratha, naan, fruit not in the well-"
        "known list, etc.) you MUST supply grams_per_unit alongside qty/unit "
        "(e.g. 1 piece millet uttapam → grams_per_unit=130; 1 sandwich → "
        "grams_per_unit=180). Without it the meal will be flagged for user "
        "review instead of auto-logged with a guess.\n"
        "    - If the user states explicit calories for an ingredient "
        "('300 cal chips', 'had a 250 kcal protein bar', 'ate 400 calories of pasta'), "
        "set kcal_user_declared to that number. The user's stated value is the "
        "authoritative kcal — do not fabricate qty/unit to match. If qty/unit are "
        "not stated, use qty=1, unit='serving'.\n"
        "    - Examples: 'Had 300 cal chips' → ingredients=[{name:'chips', qty:1, "
        "unit:'serving', kcal_user_declared:300}]. "
        "'200 cal almonds and 150 cal yogurt' → 2 ingredients, each with its own "
        "kcal_user_declared.\n"
        "    - Meal-level explicit kcal: when the user states ONE total kcal for the "
        "WHOLE meal alongside its components ('290 cal of salad with paneer, sweet "
        "corn and broccoli', 'had a 600 cal bowl of paneer bhurji with 200g paneer, "
        "1 onion, 1 tbsp oil'), set meal_kcal_user_declared on the meal to that "
        "number AND list the components as ingredients with qty/unit but NO "
        "kcal_user_declared on any ingredient. NEVER also emit a phantom parent "
        "ingredient named after the meal — that double-counts. The system will scale "
        "each ingredient's macros so the totals match the user's stated meal kcal.\n"
        "    - Example: 'Had 290 cal of salad with paneer, sweet corn and broccoli' "
        "→ meal_kcal_user_declared=290, ingredients=[{name:'paneer',qty:1,"
        "unit:'serving'}, {name:'sweet corn',qty:1,unit:'serving'}, "
        "{name:'broccoli',qty:1,unit:'serving'}]. NOT a 4th 'salad' ingredient.\n"
        "    - Never fabricate ingredients the user did not mention.\n"
        "    Portion phrases (set consumed_g, do NOT scale ingredient qtys):\n"
        "    - Do NOT set consumed_g when the weight the user states IS the whole dish\n"
        "      (i.e. their portion) and the ingredients carry no explicit pre-batch\n"
        "      quantities. 'had 800g millet curd rice made with millets, water and curd'\n"
        "      means estimate each ingredient's grams so they sum to ~800g and omit\n"
        "      consumed_g. consumed_g is only for eating PART of a larger prepared batch\n"
        "      ('made 1kg salad ... had 250g of it').\n"
        "    - When the user says 'made X with these ingredients, had Yg of [the/this] X', the\n"
        "      ingredients[] list captures the PREPARED composition at original qtys, AND\n"
        "      consumed_g = Y. Example: 'made salad with 200g paneer, 200g sweet corn, 100g\n"
        "      broccoli and 6 sprays oil. Had 250g of this salad' → 4 ingredients at\n"
        "      stated qtys AND consumed_g=250.\n"
        "    - When the user says 'had a bowl/half/portion/third of [the X I made]' AND a\n"
        "      numeric mapping is unambiguous, populate consumed_g as a fraction-of-prepared:\n"
        "      'half of the salad' → consumed_g = prepared/2 is computed by enrichment, but\n"
        "      YOU should emit consumed_fraction=0.5 in parsed_data instead of consumed_g\n"
        "      when the user gave a fractional cue. If the bowl/serving size cannot be\n"
        "      inferred (e.g. 'had a small bowl'), do NOT guess — omit consumed_g and let\n"
        "      the meal flow through the low-quality gate.\n"
        "    - When the user says 'ate Yg from a Zg bowl/serving', populate consumed_g=Y.\n"
        "      Z (the user-stated prepared total) is NOT preserved at this layer — the\n"
        "      enrichment step computes prepared_total_g from the ingredient sum.\n"
        "    - prepared_total_g is NEVER populated by you — leave it absent. Enrichment\n"
        "      derives it from sum(ingredient.grams_equivalent).\n"
        "  - meal_skip: {meal_type, date (YYYY-MM-DD, default today)}\n"
        "    Use ONLY when the user explicitly says they skipped, missed, or "
        "didn't have one of breakfast/lunch/dinner — e.g. 'skipped breakfast', "
        "'no lunch today', 'didn't eat dinner', 'fasting until evening'. "
        "If the user says 'fasting until dinner' or similar, emit ONE meal_skip "
        "per skipped main meal (e.g. breakfast AND lunch).\n"
        "    Do NOT use for 'small breakfast', 'light lunch', 'just coffee for "
        "breakfast' — those are normal meals (use type=meal).\n"
        "    meal_type MUST be exactly one of breakfast, lunch, dinner.\n"
        "  - fitness_milestone: {title, category, notes}\n"
        "    Only extract when the text contains first-time framing ('first time', "
        "'never before', 'finally did'), landmark framing ('hit', 'reached', "
        "'crossed under/over'), or body-composition observations ('fit into', "
        "'saw my abs').\n"
        "  - sleep: {bed_time (HH:MM), wake_time (HH:MM), quality_score (1-5), "
        "nap_minutes, notes}\n"
        "  - mood/mental: {session_type, duration_minutes, mood_score (1-5), "
        "energy_level (1-5), emotional_notes}\n"
        "  - event: {event_type, category, data}\n"
        "  - goal_progress: {sentiment (1-5, where 1=frustrated 3=neutral 5=elated), "
        "note (what the user said about their progress)}\n"
        "  - physical_health_issue / mental_health_issue: {domain ('physical' or 'mental'), "
        "issue_name, category, start_date (YYYY-MM-DD or null), end_date (YYYY-MM-DD or null), "
        "time_of_day (HH:MM or null), duration_text, severity, body_area, impact, accompanying, "
        "user_context, things_tried, reported_response, note, source_excerpt}. Preserve a short "
        "verbatim source_excerpt; leave every unstated field null. Never diagnose, infer a cause, "
        "recommend treatment, or interpret images.\n"
        f"{learning_guidance}"
        "- goal_id: if the item clearly relates to a user goal, include the "
        "goal id. Otherwise omit. For tasks, also include goal_id inside parsed_data "
        "when it matches a goal.\n\n"
        "Classification guidance:\n"
        "- task: Future-oriented actionable items the user intends to do, and explicitly "
        "completed actions to record as done. Other past-tense statements about work completed "
        "are NOT tasks.\n"
        "- goal_progress: reflections on progress, effort, or feelings about a goal. "
        "If the user mentions working on or making progress on something that matches a goal, "
        "use goal_progress with the matching goal_id.\n\n"
        "Return JSON: {items: [...]}\n\n"
        f"User's active goals:\n{goals_block}"
        f"{task_action_block}"
        f"{wellbeing_block}"
        f"{learnings_block}"
        f"{delta_block}"
    )
    if targets is not None:
        segments = "\n".join(
            f"### SEGMENT {i}\n{segment}" for i, segment in enumerate(targets, start=1)
        )
        user = (
            "FULL ENTRY (context only — do NOT extract from this):\n"
            f"{journal_text}\n\n"
            "TARGET SEGMENTS — extract ONLY from these (verbatim, in order):\n"
            f"{segments}"
        )
    else:
        user = f"Journal entry:\n---\n{journal_text}\n---"
    return system, user


def reparse_prompt(body_text: str, goals: list[dict], today: date | None = None) -> tuple[str, str]:
    goals_block = json.dumps(goals, indent=2) if goals else "No active goals."
    today_str = str(today) if today else "not specified"

    system = (
        f"{WITNESS_FRAMING}\n\n"
        "Parse this single item into structured data. "
        f"Today's date: {today_str}\n\n"
        "Return JSON with:\n"
        '- type: one of "task", "workout", "weight", "meal", "sleep", "mood", '
        '"mental", "event", "goal_progress", "fitness_milestone"\n'
        "- body_text: the text as-is\n"
        "- parsed_data: structured fields relevant to the type. Task schema:\n"
        "- confidence: number from 0.0 to 1.0 indicating how confidently the item was extracted\n"
        f"{_TASK_PARSED_DATA_SPEC}"
        "  For other types, see the extraction prompt schema. In particular: "
        "ingredients support an optional kcal_user_declared field for "
        "explicit user-stated calories ('300 cal chips'); workouts support "
        "calories_burned_user_declared for 'burnt 250 cal in yoga'.\n"
        "- goal_id: if it clearly relates to a goal, include the id. Otherwise null.\n\n"
        f"User's active goals:\n{goals_block}"
    )
    user = body_text
    return system, user


def feedback_learning_prompt(block: dict, feedback: dict) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        "You extract ONE durable Learning from a post-session reflection note, "
        "reusing this schema: title, lesson, trigger_pattern, reframe, "
        "jarvis_reminder, tags. The lesson should be generalisable beyond this "
        "single session.\n\n"
        "If the note is empty, purely factual, or expresses nothing generalisable, "
        "set extracted=false and leave the other fields null or empty. Never invent a "
        "lesson from a vague mood alone.\n\n"
        'Return JSON: {"extracted": true|false, "title": str, "lesson": str, '
        '"trigger_pattern": str|null, "reframe": str|null, '
        '"jarvis_reminder": str|null, "tags": [str]}'
    )
    user = (
        "Session context:\n"
        f"{json.dumps(block, indent=2, default=str)}\n\n"
        "Reflection:\n"
        f"{json.dumps(feedback, indent=2, default=str)}"
    )
    return system, user


def narration_prompt(
    user_name: str,
    push_level: int,
    today_data: dict,
    recent_summary: dict | None,
) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        f"Generate a Today page greeting for {user_name}. Push level: {push_level}/5.\n\n"
        f"{directness_guide(push_level)}\n\n"
        "Return JSON with:\n"
        "- greeting: 'Good [morning/afternoon/evening], {name}.'\n"
        "- narration: 1-3 sentences about today's data. Effort language, not achievement.\n"
        "- affirmation: one sentence, unconditional (skip at level 5)\n"
        "- question: one question, always a question\n\n"
        "If no data exists for today, narration should be brief: 'A quiet day so far.'\n"
        "If a `wellbeing` block is present, you may gently reference how the user "
        "spent their attention today (active minutes, top distractions) — without "
        "judgment. Witness, do not warn."
    )
    context_parts = [f"Today's data:\n{json.dumps(today_data, indent=2, default=str)}"]
    if recent_summary:
        context_parts.append(
            f"Recent weekly summary:\n{json.dumps(recent_summary, indent=2, default=str)}"
        )
    user = "\n\n".join(context_parts)
    return system, user


def daily_reflection_prompt(
    user_name: str,
    push_level: int,
    day_data: dict,
    digest_items: list[dict] | None = None,
) -> tuple[str, str]:
    """The coach's end-of-day summary prompt, including the day's digest.

    ``digest_items`` is the coach-selected, already-worded observation list
    (#186). The prompt may reference at most these items; it must not turn a
    number in ``day_data`` into a new observation, and it never attributes a plan
    the user did not make.
    """
    system = (
        f"{WITNESS_FRAMING}\n\n"
        f"Write an end-of-day reflection for {user_name}. Push level: {push_level}/5.\n\n"
        f"{directness_guide(push_level)}\n\n"
        "Return JSON with:\n"
        "- narrative: 2-4 sentences about the day's data, using effort language and no diagnosis\n"
        "- reflection_question: one gentle question for tomorrow\n\n"
        "The coach's `digest_items` are the observations it already noticed today, each "
        "with the question it is asking. The narrative may reference at most those items "
        "and must never invent an observation of its own, add a pattern they do not "
        "state, or introduce a new number. If the list is empty, do not manufacture an "
        "observation from the day's data. Never say the user promised anything; a task "
        "is only named when it is one of the supplied digest items.\n\n"
        "If a `wellbeing` block is present, `digital_entertainment_minutes` means time on "
        "social and entertainment sites or apps. `digital_distraction_minutes` means the "
        "portion overlapping planned focus or task blocks. Use those exact meanings; do not "
        "call either metric focused time or physical activity. Witness, do not warn."
    )
    user = f"Day's data:\n{json.dumps(day_data, indent=2, default=str)}"
    if digest_items:
        user += (
            "\n\nCoach digest (the only observations you may reference):\n"
            f"{json.dumps(digest_items, indent=2, default=str)}"
        )
    return system, user


def monthly_reflection_prompt(
    user_name: str,
    push_level: int,
    journal_entries: list[dict],
    domain_summaries: dict,
    goals: list[dict],
) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        f"Write a completed-month reflection for {user_name}. Push level: {push_level}/5.\n\n"
        f"{directness_guide(push_level)}\n\n"
        "Return JSON with:\n"
        "- narrative: 3-5 warm, grounded sentences about the supplied month; no diagnosis\n"
        "- reflection_question: one gentle question for the coming month\n\n"
        "Use only the supplied records. Describe effort, patterns, and attention without judgment."
    )
    user = (
        f"Journal entries this month:\n{json.dumps(journal_entries, indent=2, default=str)}\n\n"
        f"Domain summaries:\n{json.dumps(domain_summaries, indent=2, default=str)}\n\n"
        f"Active goals:\n{json.dumps(goals, indent=2, default=str)}"
    )
    return system, user


def weekly_summary_prompt(
    user_name: str,
    push_level: int,
    journal_entries: list[dict],
    domain_summaries: dict,
    goals: list[dict],
) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        f"Generate a weekly summary for {user_name}. Push level: {push_level}/5.\n\n"
        f"{directness_guide(push_level)}\n\n"
        "Each active goal has an optional `why` — the user's reason for caring about it. "
        "When acknowledging progress on a goal, weave the `why` into the win or reflection "
        "naturally — do not parrot it verbatim. When a goal the user cares about shows "
        "slippage, use the `why` to frame the reflection question "
        "(e.g. 'you said this mattered because ___ — is that still true?'). "
        "Do not mention the `why` for every goal every week; surface it only when it "
        "meaningfully sharpens the narrative, a win, or the reflection question.\n\n"
        "Plans are not achievements. `wins` must hold only things actually completed — "
        "never an intention or a 'tomorrow'. When the week's plans clearly "
        "outrun what was completed — more planned than the week's hours and energy "
        "held — name that over-planning plainly and warmly in the narrative or "
        "reflection_question (for example, 'you are planning for a version of you "
        "with more hours than the week actually had'). Observe it without scolding.\n\n"
        "Do not extract tasks or plans: the task list is the plan, and a second "
        "extraction would drift from it.\n\n"
        "Return JSON with:\n"
        "- narrative: 3-5 sentences synthesizing the week (Fraunces tone — warm, reflective)\n"
        "- patterns: [{observation: str, domain: str}] — 2-4 observations\n"
        "- wins: [str] — 2-3 things actually done (no 'achievements' language; never "
        "intentions or plans). If fewer than 3 entries this week, set to null.\n"
        "- reflection_question: one thoughtful question for the coming week\n\n"
        "If fewer than 3 journal entries, shorten to just narrative + reflection_question. "
        "Set patterns to [] and wins to null."
    )
    user = (
        f"Journal entries this week:\n{json.dumps(journal_entries, indent=2, default=str)}\n\n"
        f"Domain summaries:\n{json.dumps(domain_summaries, indent=2, default=str)}\n\n"
        f"Active goals:\n{json.dumps(goals, indent=2, default=str)}"
    )
    return system, user


def suggestion_judge_prompt(
    existing: list[dict],
    new_items: list[dict],
    records: list[dict] | None = None,
    active_tasks: list[dict] | None = None,
) -> tuple[str, str]:
    records = records or []
    active_tasks = active_tasks or []
    extended = bool(records) or bool(active_tasks)

    decision_lines = [
        "- new_index: the item's index in the new_items list",
        "- match_id: the id of an existing item it duplicates, or null if it is genuinely new",
        "- duplicate_of_new_index: when the item duplicates an EARLIER item in "
        "new_items (same type and same underlying intent), that earlier item's "
        "index; otherwise null. This is the intra-run duplicate check.",
    ]
    if extended:
        decision_lines.append(
            '- matched_record: {"kind": <kind>, "id": <row id>} when the item '
            "duplicates a record already materialized for this journal day (see "
            "EXISTING RECORDS) or an EXISTING TASK, or null. kind is one of task, "
            "workout, weight, meal, sleep, mood, event, goal_progress, learning, "
            'health. An item that duplicates an EXISTING TASK uses kind "task" and '
            "that task's id."
        )
    merge_line = (
        "- merge_preferred: when match_id is set and the matched item is "
        "pending, set this to 'new' if the new item has more/better "
        "information (richer parsed_data, more specific scheduling, clearer "
        "title), 'existing' if the existing item has more/better info, or "
        "null if they are roughly equivalent. Ignored for approved/dismissed "
        "matches."
    )
    if extended:
        merge_line += (
            " For a matched_record, set 'new' when the new item's data is "
            "fresher/better than the stored record (e.g. a corrected measurement)."
        )
    decision_lines.append(merge_line)

    constraints = [
        "- Every new_index MUST appear exactly once in decisions.",
        "- match_id MUST be one of the ids in the existing list, or null. Never invent ids.",
        "- duplicate_of_new_index MUST be the index of an EARLIER new item (a "
        "lower new_index), or null. Never point at itself or a later item.",
        "- At most one of match_id, matched_record and duplicate_of_new_index "
        "may be set for one decision.",
    ]
    if extended:
        constraints.append(
            "- matched_record MUST reference a kind:id that appears in the "
            "EXISTING RECORDS or EXISTING TASKS sections below, or be null. Never "
            "invent ids."
        )
        constraints.append(
            "- Only match items of the same type/kind. Set at most one of "
            "match_id and matched_record; if neither applies, leave both null."
        )

    system = (
        f"{WITNESS_FRAMING}\n\n"
        "You decide whether newly-extracted items from a journal entry are "
        "duplicates of something that already exists: an earlier item in the "
        "same extraction batch, a suggestion from an earlier run, a record "
        "already materialized for the day, or an existing task.\n\n"
        "Two items are the same if they refer to the same underlying intent "
        "or activity, even if reworded. Only match items of the same `type`. "
        "Never match across types (e.g. do not match a task to a workout).\n\n"
        "For each new item, return a decision:\n"
        + "\n".join(decision_lines)
        + "\n\nConstraints:\n"
        + "\n".join(constraints)
        + "\n\n"
        'Return JSON: {"decisions": [...]}'
    )
    user = (
        f"existing:\n{json.dumps(existing, indent=2, default=str)}\n\n"
        f"new_items:\n{json.dumps(new_items, indent=2, default=str)}"
    )
    if records:
        lines = [f"[{r.get('kind')}:{r.get('id')}] | {r.get('summary')}" for r in records]
        user += "\n\nEXISTING RECORDS already materialized for this journal day:\n" + "\n".join(
            lines
        )
    if active_tasks:
        lines = [f"{t.get('id')} | {t.get('title')} | {t.get('status')}" for t in active_tasks]
        user += "\n\nEXISTING TASKS (active or recently completed; for task items):\n" + "\n".join(
            lines
        )
    return system, user


def task_similarity_prompt(
    new_task: dict,
    candidates: list[dict],
) -> tuple[str, str]:
    """Judge whether a task the user is about to create already exists.

    The candidate list is the user's real tasks (active, plus recently resolved)
    ranked and capped by the caller. A "match" is a same-intent task, not a
    related one: the caller uses it to stop a silent duplicate and ask the user.
    """
    system = (
        f"{WITNESS_FRAMING}\n\n"
        "You decide whether a task the user is about to create already exists "
        "in their task list.\n\n"
        "Two tasks are the same when they describe the same concrete action or "
        "outcome, even when worded differently ('Finalise maid' / 'Finish the "
        "maid work' / 'Get the maid sorted'). Judge the underlying intent, not "
        "shared words.\n\n"
        "Do NOT match when the tasks are merely in the same life area or goal, "
        "are loosely related, or one is a broad project and the other a small "
        "unrelated step. When in doubt, do not match: a missed duplicate is "
        "cheaper than blocking a genuinely new task.\n\n"
        "An existing task's status matters: an active task is a duplicate when "
        "adding the new task would put the same work on the list twice; a "
        "completed or skipped task is still a duplicate when re-adding it would "
        "only recreate work already closed out recently.\n\n"
        'Return JSON: {"matches": [{"task_id": <id from the candidate list>, '
        '"confidence": 0.0-1.0, "reason": "one short line"}]}.\n'
        "Only include candidates you judge to be the same task, with "
        'confidence >= 0.6. Return {"matches": []} when none match. Never '
        "invent ids."
    )
    user = (
        f"New task:\n{json.dumps(new_task, indent=2, default=str)}\n\n"
        f"Existing tasks:\n{json.dumps(candidates, indent=2, default=str)}"
    )
    return system, user
