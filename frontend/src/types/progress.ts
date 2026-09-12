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
  day_type: "build" | "deep" | "recover" | "maintain" | null;
  quality: ProgressDayQuality;
  caption: string | null;
  wins: string[];
  challenge: string | null;
}

export interface TransformationCalendarResponse {
  goal: ProgressGoal | null;
  fronts: ProgressFront[];
  summary: ProgressSummary;
  days: ProgressDay[];
  weekly_wins: ProgressWin[];
  recovery_notes: ProgressRecoveryNote[];
}
