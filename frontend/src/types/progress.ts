import type { CommitmentState } from "./goals";

export interface ProgressGoal {
  id: string;
  name: string;
  start_date: string;
  deadline: string | null;
}

export interface ProgressFront {
  id: string;
  name: string;
  icon: string;
}

export interface ProgressSummary {
  days_with_proof: number;
  multi_front_days: number;
  recovery_days: number;
  protected_focus_minutes: number;
}

export interface ProgressWin {
  front_id: string;
  title: string;
  body: string;
}

export interface ProgressRecoveryNote {
  date: string;
  body: string;
}

export interface ProgressDayQuality {
  goal_evidence: boolean;
  plan_integrity: boolean;
  focus_depth: boolean;
  recovery: boolean;
}

export interface ProgressDay {
  date: string;
  front_ids: string[];
  quality: ProgressDayQuality;
  caption: string | null;
  wins: string[];
  challenge: string | null;
}

export interface ProgressCommitment {
  series_id: string;
  goal_id: string;
  title: string;
  cadence: string;
  /** `date_set` (fixed days) or `quota` (N times a week/month, any day) — #277. */
  cadence_kind: "date_set" | "quota";
  /**
   * The unit the quota's counts use (additive, #310). Absent on older payloads,
   * which read as the weekly behaviour. A monthly quota says "this month".
   */
  period?: "week" | "month";
  /** The commitment read's period numbers, passed through: a quota's target/done. */
  planned_this_week: number;
  done_this_week: number;
  stopped_at: string | null;
  /** One entry per day of the requested window, user-local ISO dates. */
  states: CommitmentState[];
}

export interface TransformationCalendarResponse {
  goal: ProgressGoal | null;
  fronts: ProgressFront[];
  summary: ProgressSummary;
  days: ProgressDay[];
  weekly_wins: ProgressWin[];
  recovery_notes: ProgressRecoveryNote[];
  /** Additive block so a day click needs no extra request (#263). */
  commitments?: ProgressCommitment[];
}
