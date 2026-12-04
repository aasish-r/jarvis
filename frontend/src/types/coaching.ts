/**
 * Coaching wire types (#182, #185, #186, #188, #199).
 *
 * The server owns every number here: the day line, day items, plan-vs-actual
 * and the weekly review are reads, never client arithmetic. A component that
 * needs a value this module does not carry is a signal that the contract is
 * missing a field, not that the client should compute it.
 */

/**
 * The closed eight-reason taxonomy (#178). A reason is optional on a cancel
 * (it annotates the gesture, never gates it); the backend stores it on the
 * item, so there is no disposition row.
 */
export type CoachingReason =
  | "no-cue"
  | "capacity"
  | "too-hard"
  | "unclear"
  | "avoidance"
  | "no-longer-matters"
  | "context-changed"
  | "replaced";

export interface DayLineSegment {
  kind: string;
  text: string;
}

export interface DayLine {
  date: string;
  as_of: string;
  /** The single quiet line, or null when there is nothing true to say. */
  line: string | null;
  segments: DayLineSegment[];
  /** True when the server computed nothing; the surface hides entirely. */
  zero: boolean;
}

/**
 * One day item as the coach reads it (#182/#207): the item's own outcome and
 * reason live on the block/task, so this is a read of planner/tasks state —
 * there is no nested disposition record and no `moved`/`missed` vocabulary.
 */
export interface DayItem {
  ref_type: "time_block" | "task";
  ref_id: string;
  title: string;
  status: string;
  minutes?: number | null;
  reason: CoachingReason | null;
}

export interface PlanVsActual {
  date: string;
  planned_minutes: number;
  /** Measured calendar-busy overlap. Never attention or focus. */
  away_minutes: number;
  /** Server-rendered honest label, e.g. "away 22 of 45". */
  label: string;
  items: Array<{
    title: string;
    planned_minutes: number;
    away_minutes: number;
    status: string;
  }>;
}

/**
 * A digest row's lifecycle (`coaching/digest_models.py`). `answered` is the
 * Android Done/Dropped path; `accepted` (tapped into the journal entry) and
 * `retired` (a later read found it answered) are the journal page's (#549).
 */
export type DigestItemStatus =
  | "pending"
  | "answered"
  | "expired"
  | "accepted"
  | "retired";

/** Who raised a digest row: a coaching signal, or the journal reader. */
export type DigestItemSource = "coach" | "journal";

export interface DigestItem {
  id: string;
  kind: string;
  statement: string;
  question: string;
  status: DigestItemStatus;
  carried_from: string | null;
  answer_reason: CoachingReason | null;
}

export interface DailyDigest {
  date: string;
  items: DigestItem[];
  cap: number;
}

export interface DeviceToday {
  date: string;
  as_of: string;
  day_line: DayLine;
  items: DayItem[];
  digest: DailyDigest;
}

export interface CoachPreferences {
  families: Record<string, boolean>;
  push_level: number;
  methods: Array<{ key: string; name: string; enabled: boolean }>;
}

/** The four WOOP rungs, in order. There is no milestone rung in v1. */
export interface WeeklyReviewNumbers {
  planned: number;
  done: number;
  dropped: number;
  open: number;
}

export interface WeeklyReviewPattern {
  statement: string;
  sample_size: number;
  /** The pattern's kind and measure (#557); null for patterns that predate it. */
  source?: PatternSource | null;
}

export interface WeeklyReviewBehaviour {
  text: string;
  anchor: string;
  bad_day_minimum: string;
  if_then: string;
  series_id: string | null;
}

export interface WeeklyReviewDraft {
  id: string | null;
  week_start: string;
  week_end: string;
  /** 1 numbers · 2 pattern · 3 change · 4 behaviour; 5 is complete. */
  step: number;
  numbers: WeeklyReviewNumbers | null;
  pattern: WeeklyReviewPattern | null;
  /** The owner's own answer to step 3; null until they give it. */
  change: string | null;
  /**
   * A focus pattern's proposed change, offered at step 3 until it is answered.
   * A suggestion, never the chosen change.
   */
  suggested_change?: string | null;
  behaviour: WeeklyReviewBehaviour | null;
  as_of: string;
  /** Set when the review closes a week whose change held: "Keep it as a lesson". */
  lesson_offer?: LessonOffer | null;
}

// --- Focus coaching (#557) — mirrors backend/app/domains/coaching/focus_models.py

/** Where a pattern came from. */
export type PatternKind =
  | "timing"
  | "breaker_app"
  | "pause_theme"
  | "reason"
  | "planning";

/**
 * The measure a pattern (and the change made from it) is judged by.
 * `clean_blocks`: focus blocks with no in-block opens, of all blocks in the slot.
 * `app_breaks`: blocks the app broke, of blocks it could have.
 * `theme_answers`: pause answers in the theme, of all answers.
 * `in_focus_distraction`: in-focus opens and minutes (default for a typed change).
 * `done_rate`: done of planned items (the existing planning patterns).
 */
export type PatternMeasure =
  | "clean_blocks"
  | "app_breaks"
  | "theme_answers"
  | "in_focus_distraction"
  | "done_rate";

export interface PatternSource {
  kind: PatternKind;
  measure: PatternMeasure;
  /** What the measure is narrowed to ("afternoon", "Instagram", a theme label). */
  subject?: string | null;
}

/** One side of a before-vs-since comparison, as counts (never a score). */
export interface FocusCount {
  count: number;
  /** Denominator where the measure has one ("1 of 6"). */
  of?: number | null;
  /** In-focus distraction minutes, for `in_focus_distraction`. */
  minutes?: number | null;
  /** Days the side covers. */
  days: number;
}

/** This week's change as set in the Weekly review. */
export interface FocusChangeContract {
  behaviour: string;
  anchor: string;
  if_then: string;
  bad_day_minimum: string;
}

/** `GET /coaching/focus/change` — the "This week's change" card (AC4). */
export interface FocusChange {
  /** Monday of the week the change belongs to. */
  week_start: string;
  /** Null when no change was set this week (quiet empty state). */
  change: FocusChangeContract | null;
  /** The day "since" starts: the first day of the change's week. */
  started_on: string | null;
  source: PatternSource | null;
  before: FocusCount | null;
  since: FocusCount | null;
  /** e.g. "afternoon blocks clean: 1 of 6 before, 2 of 3 since". */
  statement: string | null;
}

/** One focus Coaching Signal with its proposed change (AC13). */
export interface FocusPattern {
  id: string;
  /** Stated with its sample size. */
  statement: string;
  sample_size: number;
  proposed_change: string;
  source: PatternSource;
  reason?: CoachingReason | null;
}

/** `GET /coaching/focus/next` — null pattern before ~2 weeks of history. */
export interface FocusNext {
  pattern: FocusPattern | null;
}

/** `POST /coaching/focus/next/accept` body: a pattern id, or a "why" theme label. */
export interface FocusNextAccept {
  pattern_id?: string | null;
  theme?: string | null;
  /** With `theme`: the period the "why" card showed it for, so it always matches. */
  start?: string | null;
  period?: "week" | "month" | null;
}

export interface FocusNextAccepted {
  /**
   * Monday of the review week whose step 2 will show it: the review the Weekly
   * review opens next (last week's, or the following one once it passed step 2).
   */
  week_start: string;
  pattern: FocusPattern;
}

/** "Keep it as a lesson" offer on a review whose change held (AC17). */
export interface LessonOffer {
  text: string;
  quote: string;
}
