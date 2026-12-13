export interface MentalFocusStats {
  planned_focus_minutes: number;
  actual_focus_minutes: number;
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

export interface MentalFocusRuleEvidence {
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
  rules: MentalFocusRuleEvidence[];
  progress: FocusTrend & { has_history: boolean };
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

/** Focus blocks done and dropped (cancelled) in the window. */
export interface FocusFollowThrough {
  done: number;
  dropped: number;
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

// --- Focus week (#557) — mirrors backend/app/domains/mental/schemas.py
//
// **Distraction** is tracked-app use during a focus block (its planned window or
// an in-progress focus session) and nothing else. Tracked use outside every
// focus block is "where your time went": neutral, never called distraction.
// Every "previous" value is the previous period over the same days.

export type FocusPeriod = "week" | "month";

/** The page's three views: Day (one day) and the two periods. */
export type FocusView = "day" | FocusPeriod;

/** One headline number with its change against the previous period. */
export interface FocusFigure {
  /** Minutes, days, opens or a rating, per figure; null when nothing to measure. */
  value: number | null;
  previous: number | null;
  /** value − previous; null when either side is null. */
  change: number | null;
}

/** Follow-through as counts of focus blocks, never a rate or "missed". */
export interface FocusFollowThroughFigure {
  done: number;
  dropped: number;
  previous_done: number;
  previous_dropped: number;
}

/** The five figures at the top of the page (AC3). */
export interface FocusFigures {
  /** Focused minutes (planned minus in-block distraction). */
  focused_minutes: FocusFigure;
  /** Daily target in minutes from the owner's Memory rule. */
  target_minutes: number | null;
  /** Days (so far) whose focused minutes reached the target. */
  target_days_hit: FocusFigure;
  /** Days (so far) that had a target. */
  target_days: number;
  /** Opens of tracked apps and sites during focus blocks. */
  in_focus_opens: FocusFigure;
  follow_through: FocusFollowThroughFigure;
  /** Average check-in focus rating (1–5). */
  avg_focus_rating: FocusFigure;
}

/** One day column shared by every chart (AC5, AC6). */
export interface FocusWeekDay {
  day: string;
  focused_min: number;
  planned_min: number;
  /** The dashed target line; null with no rule. */
  target_min: number | null;
  /** Distraction: tracked-app use during focus blocks. */
  in_focus_opens: number;
  in_focus_minutes: number;
  /** Outside every focus block: neutral, never distraction. */
  outside_minutes: number;
  outside_opens: number;
  /** A day after today inside the period: drawn empty, not as zero. */
  future: boolean;
}

/** One app or site in a per-app table (canonical label). */
export interface FocusAppRow {
  label: string;
  opens: number;
  minutes: number;
  previous_opens: number;
  previous_minutes: number;
}

/** "Where your time went" totals: outside focus, neutral. */
export interface FocusOutsideTotals {
  minutes: number;
  opens: number;
  previous_minutes: number;
  previous_opens: number;
}

export interface FocusCheckIn {
  focus_rating: number | null;
  work_rating: number | null;
  note: string | null;
}

/** One focus block on the Day view. */
export interface FocusTodayBlock {
  id: string;
  /** Local HH:MM. */
  start_time: string;
  end_time: string;
  title: string;
  /** `cancelled` is drawn dashed as dropped. */
  status: "planned" | "in_progress" | "done" | "cancelled";
  planned_minutes: number;
  focused_minutes: number;
  opens: number;
  /** The app with the most in-block minutes; null for a clean block. */
  breaker_app: string | null;
  /** Minutes from block start to the first in-block open; null if clean. */
  first_slip_minute: number | null;
  check_in: FocusCheckIn | null;
}

/** A tracked-app open on the 07–23 ribbon. */
export interface FocusRibbonMark {
  /** Local minute of the day, 0–1439. */
  minute: number;
  label: string;
  minutes: number;
  /** True inside a focus block (distraction); false is a neutral outside mark. */
  in_focus: boolean;
}

export interface FocusToday {
  date: string;
  ribbon_start_hour: number;
  ribbon_end_hour: number;
  blocks: FocusTodayBlock[];
  marks: FocusRibbonMark[];
}

/** A 15-minute raise or step-down (AC14). Never auto-applied. */
export interface FocusTargetOffer {
  direction: "raise" | "step_down";
  from_minutes: number;
  to_minutes: number;
  /** Weekdays of the last five that hit (raise) or missed (step down). */
  count: number;
  of_days: number;
  statement: string;
}

/** The Target strip. */
export interface FocusTarget {
  rule_id: string | null;
  rule_text: string | null;
  minutes: number | null;
  offer: FocusTargetOffer | null;
}

/** A Memory lesson about focus under "What works for you" (AC17). */
export interface FocusLesson {
  id: string;
  text: string;
  quote: string | null;
  saved_at: string;
  /** Where it was saved, in words. */
  saved_from: string | null;
}

export type FocusThemeIdeaAction =
  | "make_change"
  | "ask_jarvis"
  | "mark_as_work";

/** The one idea on a top theme (AC12). */
export interface FocusThemeIdea {
  text: string;
  action: FocusThemeIdeaAction;
  /** For `mark_as_work`: the tracked item to set to category `professional`. */
  tracked_item_id: string | null;
}

/** Pause answers grouped under a label in the owner's own words. */
export interface FocusTheme {
  label: string;
  count: number;
  /** One answer from the theme, verbatim. */
  example_quote: string;
  /** A coaching reason value the theme matches. */
  reason: string | null;
  idea: FocusThemeIdea | null;
}

/** How pauses in the period ended (AC11). */
export interface FocusPauseCounts {
  total: number;
  back: number;
  skip: number;
  answered: number;
}

/** "Why you opened them during focus" (AC12); themes empty below min_answers. */
export interface FocusWhy {
  answer_count: number;
  min_answers: number;
  themes: FocusTheme[];
  pauses: FocusPauseCounts;
}

/** `GET /mental/focus-week` — everything the Focus page draws. */
export interface FocusWeek {
  period: FocusPeriod;
  start: string;
  end: string;
  previous_start: string;
  previous_end: string;
  today: string;
  figures: FocusFigures;
  days: FocusWeekDay[];
  in_focus_apps: FocusAppRow[];
  outside_apps: FocusAppRow[];
  outside_totals: FocusOutsideTotals;
  target: FocusTarget;
  lessons: FocusLesson[];
  why: FocusWhy;
}

export interface FocusTargetAccept {
  direction: "raise" | "step_down";
  to_minutes: number;
}

export interface FocusTargetAccepted {
  rule_id: string;
  rule_text: string;
  minutes: number;
}

// --- The pause (#557, device-token plane; typed here for parity)

export interface PauseWindow {
  time_block_id: string;
  title: string;
  /** UTC instants. */
  starts_at: string;
  ends_at: string;
  source: "planned" | "session";
}

export interface PauseTrackedItem {
  id: string;
  kind: "web" | "android";
  domain: string | null;
  app_package: string | null;
  label: string;
  /** True only when pause_enabled and not category `professional`. */
  pauses: boolean;
}

export interface PauseContext {
  now: string;
  running: PauseWindow | null;
  minutes_left: number | null;
  windows: PauseWindow[];
  change: string | null;
  /** Up to 3 of the owner's most-used recent theme labels. */
  shortcuts: string[];
  tracked: PauseTrackedItem[];
  open_minutes: number;
}

export type PauseOutcome = "back" | "skip" | "answered";

export interface PauseRequest {
  outcome: PauseOutcome;
  platform: "web" | "android";
  domain?: string | null;
  app_package?: string | null;
  time_block_id?: string | null;
  occurred_at?: string | null;
  answer?: string | null;
  shortcut?: string | null;
}

export interface PauseAction {
  kind: "split_task";
  task_id: string;
  task_title: string;
}

export interface PauseReply {
  headline: string;
  body: string;
  action: PauseAction | null;
}

export interface PauseResponse {
  id: string;
  outcome: PauseOutcome;
  reply: PauseReply | null;
  theme: string | null;
  open_minutes: number;
}

/** One pause during focus on the chosen day, with the owner's answer. */
export interface FocusDayPause {
  id: string;
  /** Local HH:MM the pause was shown. */
  time: string;
  /** The app or site that opened. */
  label: string;
  outcome: "back" | "skip" | "answered";
  answer: string | null;
}

/** One day of focus: the Day view (`GET /mental/focus-day`). */
export interface FocusDay {
  date: string;
  today: string;
  focused_minutes: number;
  planned_minutes: number;
  target_minutes: number | null;
  block_count: number;
  in_focus_opens: number;
  outside_minutes: number;
  /** The day's blocks (a running one is `in_progress`) and marks. */
  detail: FocusToday;
  pauses: FocusDayPause[];
  pause_counts: FocusPauseCounts;
}
