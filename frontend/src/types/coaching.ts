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
  change: string | null;
  behaviour: WeeklyReviewBehaviour | null;
  as_of: string;
}
