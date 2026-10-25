import type { LifeArea } from "./api";

/**
 * A recurring occurrence's repeat rule, echoed read-only from the internal
 * series anchor. The anchor itself is never a user-visible noun.
 */
export interface TaskRepeatRule {
  freq: string;
  interval: number;
  /** Weekday indexes, 0 = Monday … 6 = Sunday. */
  weekdays: number[];
  month_day: number | null;
  /** Inclusive end date, `YYYY-MM-DD`. */
  until: string | null;
  count: number | null;
  /** The anchor's first rule date. */
  start_date: string | null;
}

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
}

export type TaskUpdate = Partial<TaskResponse>;

export interface TaskEvent {
  id: string;
  task_id: string;
  from_status: string;
  to_status: string;
  reason: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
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
