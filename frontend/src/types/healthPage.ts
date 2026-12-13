// Mirror of `backend/app/domains/health/page/contract.py` (#555, ADR-0061).
// Change both together. Every card is derived on each read; nothing is stored
// except the viewer's Pin/Hide arrangement.

export type HealthCardKind =
  | "weight"
  | "food"
  | "sleep"
  | "activity"
  | "cycle"
  | "condition";

export type HealthChartForm =
  | "line"
  | "bars"
  | "heatmap"
  | "weekly_bars"
  | "cycle_lengths";

export interface HealthChartPoint {
  /** ISO date (or week start). */
  x: string;
  y: number | null;
  row: number | null;
  col: number | null;
  highlight: boolean;
  /**
   * The 7-day average at this point. The card's points do not carry it (the
   * chart works it out); the large weight chart takes the server's own.
   */
  ma7?: number | null;
}

export interface HealthCardChart {
  form: HealthChartForm;
  /** Written at the chart's left: "30 days", "14 nights", "13 weeks". */
  range_label: string;
  points: HealthChartPoint[];
  target: number | null;
  unit: string | null;
}

/**
 * "day_meals" | "day_workouts" | "visit_brief:<id>" | "goal:<id>" | "episodes:<id>"
 * (a condition's Episodes ▾, opened in place in the card).
 */
export type HealthFooterLink = string;

export interface HealthFooterItem {
  text: string;
  link: HealthFooterLink | null;
}

export interface HealthGoalHabit {
  title: string;
  done: number;
  planned: number;
}

export interface HealthCardGoal {
  id: string;
  name: string;
  progress: string | null;
  pace: "on" | "behind" | null;
  habits: HealthGoalHabit[];
}

export interface HealthCardData {
  /** "weight" | "food" | "sleep" | "activity" | "cycle" | "condition:<id>" */
  key: string;
  kind: HealthCardKind;
  title: string;
  value: string | null;
  sentence: string | null;
  chart: HealthCardChart | null;
  footer: HealthFooterItem[];
  /** What to tell Jarvis when the card has nothing for today. */
  empty_line: string | null;
  chip: "Body" | "Mind" | null;
  pinned: boolean;
  needs_attention: boolean;
  last_activity: string | null;
  goal: HealthCardGoal | null;
}

export interface HealthTodayFigure {
  text: string;
  card_key: string | null;
}

export interface HealthAttentionRow {
  text: string;
  card_key: string | null;
  brief_id: string | null;
}

export interface HealthHiddenCard {
  key: string;
  title: string;
}

export interface HealthPrompt {
  text: string;
  kind: "prompt" | "tip";
  tip_key: string | null;
}

/** A condition marked Done: named on the quiet "Resolved:" line, with Reopen. */
export interface HealthResolvedCondition {
  id: string;
  title: string;
}

export interface HealthPage {
  owner_id: string;
  is_owner: boolean;
  generated_at: string;
  needs_attention: HealthAttentionRow[];
  today: HealthTodayFigure[];
  cards: HealthCardData[];
  hidden: HealthHiddenCard[];
  resolved: HealthResolvedCondition[];
  day_one: boolean;
  prompts: HealthPrompt[];
}

export interface HealthCardPlacement {
  pinned?: boolean;
  hidden?: boolean;
}
