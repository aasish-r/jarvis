import type { LifeArea } from "./api";
import type { RecurrenceOut } from "./recurrence";

export interface GoalResponse {
  id: string;
  name: string;
  description: string | null;
  why: string;
  category: string | null;
  life_area?: LifeArea;
  parent_goal_id?: string | null;
  target_value: number | null;
  current_value: number | null;
  unit: string | null;
  deadline: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface GoalProgressResponse {
  id: string;
  goal_id: string;
  note: string;
  sentiment: number;
  status: string;
  date: string;
  created_at: string;
}

export interface GoalSummary {
  id: string;
  name: string;
  life_area: LifeArea;
  status: string;
}

export interface GoalCreate {
  name: string;
  description?: string;
  why?: string;
  category?: string;
  life_area?: LifeArea;
  parent_goal_id?: string | null;
  target_value?: number;
  unit?: string;
  deadline?: string;
}

export type GoalUpdate = Partial<GoalResponse>;

/**
 * A goal-linked repeating task (a commitment) as the `goals.list` payload
 * carries it: additive to the goal summary, so older payloads still work.
 * A commitment is a view over a `TaskSeries` and its occurrence rows; there is
 * no stored commitment object (#263).
 */
export type CommitmentDayState =
  | "done"
  | "skipped"
  | "missed"
  | "open"
  | "planned"
  | "not_planned";

export interface CommitmentState {
  /** User-local ISO date. */
  date: string;
  state: CommitmentDayState;
}

export interface GoalCommitment {
  series_id: string;
  goal_id: string;
  title: string;
  cadence: string;
  /**
   * How the schedule is expressed. A quota ("N times a week, any day") names
   * no day: its row reads only `done` / `not_planned` days and never a weekday.
   * Additive, so older payloads omit it (read as `date_set`).
   */
  cadence_kind?: "date_set" | "quota";
  /**
   * The unit the quota's counts use (additive, #310). Absent on older payloads,
   * which read as the weekly behaviour.
   */
  period?: "week" | "month";
  /**
   * The series rule the habit row's edit affordance opens (additive, #310). A
   * stopped series reads `null`; absent means "read from the occurrence row".
   */
  repeat?: RecurrenceOut | null;
  /** First planned day, ISO date. */
  since: string;
  stopped_at: string | null;
  planned_this_week: number;
  done_this_week: number;
  left_this_week: number;
  states: CommitmentState[];
}
