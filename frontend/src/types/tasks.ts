import type { LifeArea } from "./api";
import type {
  QuotaPeriod,
  RecurrenceCadence,
  RecurrenceFreq,
  RecurrenceOut,
  RecurrenceWireInput,
} from "./recurrence";

/**
 * A recurring occurrence's repeat rule, echoed read-only from the internal
 * series anchor. The anchor itself is never a user-visible noun. The rule shape
 * is shared with the Planner's slot series (`types/recurrence`).
 */
export type TaskRepeatRule = RecurrenceOut;

export interface TaskResponse {
  id: string;
  user_id: string;
  reference_number: number;
  title: string;
  description: string | null;
  priority: number;
  status: string;
  due_date: string | null;
  goal_id: string | null;
  life_area?: LifeArea;
  source_id: string | null;
  ai_reasoning: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  completed_at: string | null;
  deferred_count: number;
  sort_rank: number;
  comment_count: number;
  created_at: string;
  updated_at: string;
  goal_name?: string | null;
  // Recurring-task read contract (T2): the occurrence's series identity, the
  // rule it follows, its human cadence label and the derived Missed flag.
  // Optional so lighter payloads that predate recurrence still type-check.
  series_id?: string | null;
  repeat?: TaskRepeatRule | null;
  repeat_label?: string | null;
  missed?: boolean;
  // Create-route context (ADR-0039 amendment): a same-intent task the user
  // completed recently. Context only — the create already happened. Reads never
  // populate these.
  completed_match?: SimilarTaskSummary | null;
  completed_match_note?: string | null;
}

/**
 * The narrowing predicate shared by every task read and by the Assistant's
 * `tasks.list` capability. Every field is optional and intersects with the
 * others, so one value can express "high-priority work due this week".
 */
export interface TaskFilter {
  /** Exact priority: 1 (highest) through 5 (lowest). */
  priority?: number;
  /** The task's life area. */
  life_area?: LifeArea;
  /** The owning goal's id; unknown ids match nothing rather than erroring. */
  goal_id?: string;
  /** Exclusive upper bound on the due date, as a local `YYYY-MM-DD`. */
  due_before?: string;
  /** Inclusive lower bound on the due date, as a local `YYYY-MM-DD`. */
  due_after?: string;
  /** Exclusive upper bound on the scheduled date, as a local `YYYY-MM-DD`. */
  scheduled_before?: string;
  /** Inclusive lower bound on the scheduled date, as a local `YYYY-MM-DD`. */
  scheduled_after?: string;
  /** Exclusive upper bound on the created date, as a `YYYY-MM-DD`. */
  created_before?: string;
  /** Inclusive lower bound on the created date, as a `YYYY-MM-DD`. */
  created_after?: string;
  /** Only tasks with no scheduled date. */
  unscheduled?: boolean;
  /** Only recurring occurrences (true) or only one-off tasks (false). */
  recurring?: boolean;
  /** Free text matched against the title and description. */
  q?: string;
}

/**
 * The `TaskFilter`-shaped result of interpreting a natural-language sentence.
 * Field names mirror the server predicate: free text arrives as `query`, which
 * the page maps to the `q` URL param.
 */
export interface ParsedTaskFilter {
  status?: string | null;
  priority?: number | null;
  life_area?: LifeArea | null;
  goal_id?: string | null;
  due_after?: string | null;
  due_before?: string | null;
  scheduled_after?: string | null;
  scheduled_before?: string | null;
  created_after?: string | null;
  created_before?: string | null;
  unscheduled?: boolean | null;
  query?: string | null;
}

/**
 * A task read's payload plus the count for that view before the priority
 * filter, read from the `X-Total-Count` response header.
 */
export interface TaskListResult<T> {
  data: T;
  /** Null when the server omits the header, so callers fall back to the shown count. */
  total: number | null;
}

/**
 * One task the create route thinks looks like the task being added. The route
 * returns these on a 409 instead of creating; the user confirms or opens one.
 */
export interface SimilarTaskSummary {
  /** The task id, or the series id for a repeating task with no row yet. */
  id: string;
  /** Null for a repeating task whose next day is still ahead (no row yet). */
  reference_number: number | null;
  title: string;
  status: string;
  /** For a row-less repeating task: its next occurrence (null for a quota). */
  scheduled_date: string | null;
  completed_at: string | null;
  /** Set when the match is a repeating series rather than a task row. */
  series_id?: string | null;
}

export interface TaskCreate {
  title: string;
  description?: string;
  priority?: number;
  due_date?: string;
  goal_id?: string;
  life_area?: LifeArea;
  estimated_minutes?: number;
  effort_level?: string;
  effort_category?: string;
  scheduled_date?: string;
  scheduled_time?: string;
  /** A repeat rule creates the internal series anchor; absent means one-off. */
  repeat?: RecurrenceWireInput;
  /** The user saw the similar-task candidates and chose to create anyway. */
  confirm_similar?: boolean;
}

/**
 * The update payload. `repeat` is the write rule (a `null` stops the series)
 * rather than the read rule echoed on a task. Omitted fields are unchanged.
 */
export type TaskUpdate = Omit<Partial<TaskResponse>, "repeat"> & {
  repeat?: RecurrenceWireInput | null;
};

/**
 * The create response when a repeat rule's first occurrence is in the future:
 * no task row exists yet, so the API returns the series identity and the first
 * date instead of inventing a task (the design forbids future rows).
 */
export interface TaskSeriesCreatedResponse {
  series_id: string;
  repeat: TaskRepeatRule;
  repeat_label: string;
  first_occurrence_date: string;
  /** See `TaskResponse.completed_match` — context, never a blocker. */
  completed_match?: SimilarTaskSummary | null;
  completed_match_note?: string | null;
}

/**
 * The create response when a quota repeat is created (#272). A quota names no
 * day, so there is no task row and no `first_occurrence_date` to invent; the
 * payload carries the anchor's identity plus the current period and target.
 */
export interface TaskQuotaCreatedResponse {
  series_id: string;
  repeat: TaskRepeatRule;
  repeat_label: string;
  period_start: string;
  period_end: string;
  target_count: number;
  /** See `TaskResponse.completed_match` — context, never a blocker. */
  completed_match?: SimilarTaskSummary | null;
  completed_match_note?: string | null;
}

/**
 * `POST /tasks` returns today's ordinary task, the future-start series, or the
 * quota payload when the rule's cadence is `quota`.
 */
export type TaskCreateResponse =
  | TaskResponse
  | TaskSeriesCreatedResponse
  | TaskQuotaCreatedResponse;

/**
 * The series-addressed edit/stop echo (`PATCH /tasks/series/{series_id}`). A
 * quota has no occurrence row to address, so this is the only user-reachable
 * write that changes its target/cadence or stops it. `repeat` is null when a
 * stop was requested.
 */
export interface TaskSeriesResponse {
  series_id: string;
  repeat: TaskRepeatRule | null;
  repeat_label: string | null;
  period_start: string | null;
  period_end: string | null;
  target_count: number | null;
}

export interface TaskEvent {
  id: string;
  task_id: string;
  from_status: string;
  to_status: string;
  reason: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

/**
 * The optional schedule rule the task parser recognises in quick-add text
 * (T9 #245). Mirrors the backend `RepeatRuleInput` on the parse response; every
 * field except `freq` may be null/omitted when the model was unsure.
 */
export interface ParsedTaskRepeat {
  /** `quota` means "N times a week, any day": no weekdays, only the target. */
  cadence?: RecurrenceCadence | null;
  period?: QuotaPeriod | null;
  target_count?: number | null;
  freq: RecurrenceFreq;
  interval?: number | null;
  weekdays?: number[] | null;
  month_day?: number | null;
  until?: string | null;
  count?: number | null;
}

export interface ParsedTaskResponse {
  title: string;
  description: string | null;
  priority: number;
  due_date: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  goal_id: string | null;
  life_area?: LifeArea;
  ai_reasoning: string | null;
  /** The parsed repeat draft; null/absent for sentences with no schedule. */
  repeat?: ParsedTaskRepeat | null;
}

export interface ArrangementItem {
  task_id: string;
  suggested_date: string;
  suggested_time: string | null;
  reasoning: string;
}

export interface PlanWeekResponse {
  week_summary: string;
  arrangements: ArrangementItem[];
}

export interface TaskInsight {
  type: string;
  severity: string;
  message: string;
  detail: string | null;
  task_id: string | null;
  date: string | null;
}

export type BoardStatus =
  | "pending_review"
  | "confirmed"
  | "scheduled"
  | "in_progress"
  | "done"
  | "skipped";

export interface BoardTasks {
  pending_review: TaskResponse[];
  confirmed: TaskResponse[];
  scheduled: TaskResponse[];
  in_progress: TaskResponse[];
  done: TaskResponse[];
  skipped: TaskResponse[];
}

/**
 * A quota's derived period card (#272). A quota is a cadence on the internal
 * series anchor, never a Task row: the card is computed from the anchor plus its
 * completions, so it can appear while the week's target is unmet and vanish once
 * met without a synthetic task. The copy is server-derived (`cadence_label`,
 * `progress_label`) so the board and the week line agree on one wording.
 */
export interface QuotaCard {
  series_id: string;
  title: string;
  goal_id: string | null;
  /** The quota's period; v1 is always `week`. */
  period: string;
  period_start: string;
  period_end: string;
  target_count: number;
  done_count: number;
  remaining: number;
  met: boolean;
  /** e.g. "3 times a week". */
  cadence_label: string;
  /** e.g. "1 of 3 this week · 2 left" (never an inverted ratio when over). */
  progress_label: string;
}
