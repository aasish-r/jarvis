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

export type HealthEverydayKind = "weight" | "food" | "sleep" | "activity";

/** One day of the week strip (#581). */
export interface HealthDayPill {
  /** ISO date. */
  date: string;
  /** Anything the viewer may see was logged that day. */
  logged: boolean;
}

/** An episode of a condition overlapping the day. */
export interface HealthDayEpisode {
  issue_id: string;
  title: string;
  severity: number | null;
  /** `condition:<surviving issue id>`. */
  card_key: string;
}

/**
 * `GET /api/health/page/day` (#581): the Day card under the week strip. Meals and
 * workouts come from their own per-day reads; this carries the rest.
 * Mirror of `HealthDayResponse` in `backend/app/health_page/contract.py`.
 */
export interface HealthDay {
  owner_id: string;
  /** ISO date shown. */
  date: string;
  /** The record's local today (ISO). */
  today: string;
  /** 7 pills, oldest first; the current week ends today. */
  week: HealthDayPill[];
  /** The owner's everyday kinds that have a card; empty for a shared viewer. */
  kinds: HealthEverydayKind[];
  kcal: number | null;
  protein_g: number | null;
  /** The night that ended that morning. */
  sleep_minutes: number | null;
  steps: number | null;
  weight_kg: number | null;
  episodes: HealthDayEpisode[];
  /** e.g. "Period · day 2"; only with period access. */
  cycle_line: string | null;
}

export interface HealthCardPlacement {
  pinned?: boolean;
  hidden?: boolean;
}
