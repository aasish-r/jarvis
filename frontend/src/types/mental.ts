import type { SessionMissedReason } from "./planner";

export interface FocusHabit {
  id: string;
  title: string;
  match_keywords: string[] | null;
  active: boolean;
  sort_rank: number;
  created_at: string;
  updated_at: string;
}

export interface FocusHabitCreate {
  title: string;
  match_keywords?: string[] | null;
  active?: boolean;
  sort_rank?: number | null;
}

export interface FocusHabitUpdate {
  title?: string | null;
  match_keywords?: string[] | null;
  active?: boolean | null;
  sort_rank?: number | null;
}

export interface MentalFocusHabitState {
  id: string;
  title: string;
  done: boolean;
  source: string | null;
  evidence: string | null;
}

export interface MentalFocusStats {
  planned_focus_minutes: number;
  actual_focus_minutes: number;
  quality_score: number | null;
  distraction_opens: number;
  slipped_minutes: number;
}

export interface MentalFocusBlock {
  id: string;
  start_time: string;
  end_time: string;
  title: string;
  planned_minutes: number;
  focused_minutes: number;
  slipped_minutes: number;
  opens: number;
  top_distraction: string | null;
}

export interface MentalFocusDistraction {
  label: string;
  opens: number;
  active_minutes: number;
  context: string;
}

export interface MentalFocusDashboard {
  date: string;
  stats: MentalFocusStats;
  blocks: MentalFocusBlock[];
  top_distractions: MentalFocusDistraction[];
  habits: MentalFocusHabitState[];
  today: FocusCoachToday;
}

export interface MentalFocusOverviewBlock {
  status: "clean" | "distracted";
  distraction_minutes: number;
}

export interface MentalFocusSummary {
  required_focus_minutes: number | null;
  today_focus_minutes: number;
  in_block_distraction_minutes: number;
  blocks: MentalFocusOverviewBlock[];
}

export interface MentalFocusGuidelineEvidence {
  id: string;
  text: string;
  status: "on_track" | "behind" | "awaiting_evidence";
  detail: string;
}

export interface MentalFocusDayDistractions {
  minutes: number;
  opens: number;
  sources: Array<{ label: string; opens: number; active_minutes: number }>;
  segments: Array<Record<string, unknown>>;
  by_hour: Array<Record<string, unknown>>;
}

export interface MentalFocusOverview {
  date: string;
  focus_summary: MentalFocusSummary;
  day_distractions: MentalFocusDayDistractions;
  guidelines: MentalFocusGuidelineEvidence[];
  habits: MentalFocusHabitState[];
  progress: FocusTrend & { has_history: boolean };
  coaching: FocusSuggestion[];
}

export interface FocusSuggestion {
  kind: string;
  headline: string;
  body: string;
  evidence: string;
  composed: boolean;
}

export interface FocusTrendDay {
  day: string;
  focus_quality: number | null;
  work_quality: number | null;
  planned_min: number;
  focused_min: number;
  opens: number;
  below_baseline: boolean;
}

export interface FocusFollowThrough {
  done: number;
  missed: number;
  rate: number;
}

export interface FocusRupture {
  label: string;
  opens: number;
}

export interface FocusPlanVsReality {
  planned_min: number;
  focused_min: number;
  note: string | null;
}

export interface FocusTrend {
  days: FocusTrendDay[];
  follow_through: FocusFollowThrough;
  top_ruptures: FocusRupture[];
  plan_vs_reality: FocusPlanVsReality;
  has_history?: boolean;
}

export interface FocusCoachTodaySession {
  block_id: string;
  title: string;
  start: string;
  end: string;
  status: string | null;
  feedback: {
    focus_rating: number | null;
    work_rating: number | null;
    missed_reason?: SessionMissedReason | null;
    note: string | null;
  } | null;
}

export interface FocusCoachToday {
  sessions: FocusCoachTodaySession[];
}

export interface FocusCoachResponse {
  suggestions: FocusSuggestion[];
  trend: FocusTrend;
  today: FocusCoachToday;
}
