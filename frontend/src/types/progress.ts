/**
 * The Goals page's history read (#554): `GET /api/progress/goal-history`.
 */

/**
 * One thing done on one day for the goal or one of its descendants. A `habit`
 * is done when its commitments state for that date is `done` (the same counting
 * contract as the habit marks); a `task` is a one-off linked task, bucketed by
 * the user-local date it was completed.
 */
export interface GoalHistoryDoneItem {
  kind: "habit" | "task";
  title: string;
  goal_id: string;
  goal_name: string;
  series_id: string | null;
  task_id: string | null;
}

/** One user-local ISO date of the window; a day after today has no items. */
export interface GoalHistoryDay {
  date: string;
  done: GoalHistoryDoneItem[];
}

/** One progress note of the goal or a descendant: all dates, newest first. */
export interface GoalHistoryNote {
  id: string;
  goal_id: string;
  goal_name: string;
  date: string;
  note: string;
  /** 1–5, how the owner felt. */
  sentiment: number;
}

export interface GoalHistoryResponse {
  goal_id: string;
  start: string;
  end: string;
  /** One entry per date in `[start, end]`, rolled up over all descendants. */
  days: GoalHistoryDay[];
  /** Not limited to the window: every progress note, newest first. */
  notes: GoalHistoryNote[];
}
