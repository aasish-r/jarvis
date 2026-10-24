/**
 * Coaching wire types (#182, #185, #186, #188, #199).
 *
 * The server owns every number here: the day line, dispositions, plan-vs-actual
 * and the weekly review are reads, never client arithmetic. A component that
 * needs a value this module does not carry is a signal that the contract is
 * missing a field, not that the client should compute it.
 */

/** The three terminal dispositions a day item may carry (Ruling 1). */
export type DispositionOutcome = "done" | "moved" | "dropped";

/**
 * The closed eight-reason taxonomy (#178). A reason is optional on a `dropped`
 * disposition (it is the annotation of the cancel gesture, never a gate); the
 * digest answer flow still asks for one.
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

/** One item a disposition can be written against. */
export type DispositionRefType = "time_block" | "task";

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
 * Where a moved item went (#207). One shape per ref type: a block carries the
 * destination wall-clock start/end and its recurrence scope; a task carries its
 * scheduled date/time or the backlog flag. Never both.
 */
export interface MoveDestination {
  ref_type?: DispositionRefType;
  starts_at?: string | null;
  ends_at?: string | null;
  scope?: "this" | "following" | "all" | null;
  scheduled_date?: string | null;
  scheduled_time?: string | null;
  backlog?: boolean;
}

export interface StoredDisposition {
  status: DispositionOutcome;
  reason: CoachingReason | null;
  note: string | null;
  resolved_at: string | null;
  /** The user-local day the outcome belongs to (#207); a move is unresolved again later. */
  resolution_day?: string | null;
  destination?: MoveDestination | null;
}

export interface DayItem {
  ref_type: DispositionRefType;
  ref_id: string;
  title: string;
  status: string;
  minutes: number | null;
  disposition: StoredDisposition | null;
}

export interface DispositionResult {
  item: DayItem;
  next_step: string;
  day_line: string | null;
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

export interface DigestItem {
  id: string;
  kind: string;
  statement: string;
  question: string;
  status: "pending" | "answered" | "expired";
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
  moved: number;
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
