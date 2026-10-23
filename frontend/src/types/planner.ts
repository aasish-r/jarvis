import type { LifeArea } from "./api";
import type { GoalSummary } from "./goals";

export type BlockType = "task" | "focus" | "break" | "personal" | "meeting";
export type SlotSource = "manual" | "ai" | "telegram";
export type SlotStatus =
  | "planned"
  | "in_progress"
  | "done"
  | "missed"
  | "cancelled";
export type EffortCategory =
  | "deep_work"
  | "errand"
  | "admin"
  | "creative"
  | "social"
  | "exercise";

// ---- Recurring slot series ----

export type RecurrenceFreq = "daily" | "weekly" | "monthly";
export type RecurrenceScope = "this" | "following" | "all";

/** 0 = Monday … 6 = Sunday, matching the backend `dow_mask`. */
export type WeekdayIndex = 0 | 1 | 2 | 3 | 4 | 5 | 6;

export interface RecurrenceInput {
  freq: RecurrenceFreq;
  interval: number;
  weekdays: number[];
  month_day: number | null;
  until: string | null;
  count: number | null;
}

/** The rule echoed back on a materialized occurrence. */
export interface RecurrenceOut extends RecurrenceInput {
  start_date?: string | null;
  end_date?: string | null;
}

// ---- Planner API types (Phase 10 — DayPlan boundary) ----

export interface TaskSummaryOut {
  id: string;
  title: string;
  priority: number;
  effort_category: string | null;
  goal_id: string | null;
  life_area?: LifeArea;
  due_date: string | null;
  estimated_minutes: number | null;
  completed_at: string | null;
}

export interface TimeBlockOut {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string | null;
  block_type: BlockType;
  source: SlotSource;
  status: SlotStatus;
  effort_category: EffortCategory | null;
  life_area?: LifeArea;
  notes: string | null;
  goal?: GoalSummary | null;
  tasks: TaskSummaryOut[];
  reality?: RealityBlock | null;
  feedback?: SessionFeedbackOut | null;
  series_id?: string | null;
  recurrence?: RecurrenceOut | null;
}

export interface CompletionOut {
  slot: TimeBlockOut;
  summary: string;
  done_today: number;
  planned_today: number;
  milestone: string | null;
}

export interface MomentumDay {
  date: string;
  showed_up: boolean;
}

export interface MomentumSeriesEffort {
  series_id: string;
  title: string;
  cadence: string;
  done: number;
  planned: number;
}

export interface MomentumOut {
  date: string;
  window_days: number;
  days_shown_up: number;
  days: MomentumDay[];
  series_effort: MomentumSeriesEffort[];
  quiet_week: boolean;
}

export type SessionMissedReason =
  | "tired"
  | "interrupted"
  | "avoiding"
  | "unclear_what_to_do"
  | "chose_something_else";

export interface RealityOpen {
  at: string;
  label: string;
  duration_seconds: number;
  big: boolean;
}

export interface RealityBlock {
  opens: RealityOpen[];
  small_count: number;
  small_seconds: number;
  big_count: number;
  big_seconds: number;
  total_lost_seconds: number;
  total_opens: number;
  focused_seconds: number;
  planned_seconds: number;
}

export interface SessionFeedbackOut {
  id: string;
  time_block_id: string;
  focus_rating: number;
  work_rating: number;
  missed_reason: SessionMissedReason | null;
  note: string | null;
  learning_id: string | null;
}

export interface SessionFeedbackCreate {
  focus_rating?: number | null;
  work_rating?: number | null;
  missed_reason?: SessionMissedReason | null;
  note?: string | null;
}

export interface SessionFeedbackUpdate {
  focus_rating?: number;
  work_rating?: number;
  missed_reason?: SessionMissedReason | null;
  note?: string | null;
}

export interface RuleViolation {
  gcal_event_id: string | null;
  time_block_id: string | null;
  summary: string;
  reason: string;
}

export interface GenericProgress {
  text: string;
}

export interface GuidelineProgress {
  guideline_id: string;
  kind: "generic";
  is_hard: boolean;
  dow_applies_today: boolean;
  generic: GenericProgress;
  rule_violations: RuleViolation[];
}

export type GCalEvent = Record<string, unknown>;

export interface PlannerDigitalWellbeingSegment {
  start: string;
  end: string;
  opens: number;
  active_minutes: number;
  overlaps_planned_focus: boolean;
  label?: string;
  category?: string;
}

export interface PlannerFocusSummaryBlock {
  id: string;
  title: string;
  status: "clean" | "distracted";
  distraction_minutes: number;
}

export interface PlannerFocusSummary {
  required_focus_minutes: number | null;
  today_focus_minutes: number;
  in_block_distraction_minutes: number;
  in_block_distraction_opens?: number;
  blocks: PlannerFocusSummaryBlock[];
}

export interface PlannerDigitalWellbeing {
  segments: PlannerDigitalWellbeingSegment[];
  focus_block_compliance: Array<{
    id?: string;
    title?: string;
    status: "clean" | "distracted";
    distraction_minutes: number;
  }>;
  focus_summary: PlannerFocusSummary;
}

export interface DayPlan {
  date: string;
  scheduled_blocks: TimeBlockOut[];
  gcal_events: GCalEvent[];
  unscheduled_tasks: TaskSummaryOut[];
  guidelines: GuidelineProgress[];
  digital_wellbeing: PlannerDigitalWellbeing;
}

export interface SlotCreateRequest {
  title?: string | null;
  block_type: BlockType;
  source?: SlotSource;
  starts_at: string;
  ends_at: string;
  life_area?: LifeArea;
  effort_category?: EffortCategory | null;
  notes?: string | null;
  task_ids?: string[];
  goal_id?: string | null;
  recurrence?: RecurrenceInput | null;
}

export interface SlotUpdateRequest {
  title?: string | null;
  starts_at?: string | null;
  ends_at?: string | null;
  block_type?: BlockType | null;
  life_area?: LifeArea;
  effort_category?: EffortCategory | null;
  notes?: string | null;
  task_ids?: string[] | null;
  goal_id?: string | null;
  recurrence?: RecurrenceInput | null;
  scope?: RecurrenceScope;
  clear_recurrence?: boolean;
  occurrence_date?: string;
}

// ---- AI Day Planner types (Phase 11) ----

export interface ProposedBlock {
  starts_at: string;
  ends_at: string;
  block_type: string;
  effort_category: string | null;
  life_area?: LifeArea;
  task_ids: string[];
  reasoning: string;
  is_existing_move: boolean;
}

export interface SkippedTask {
  task_id: string;
  reasoning: string;
}

export interface ProposedDayPlan {
  blocks: ProposedBlock[];
  skipped_tasks: SkippedTask[];
  plan_summary: string;
}

export interface AiPlanResponse {
  error: boolean;
  proposal?: ProposedDayPlan;
  soft_warnings?: Array<{
    guideline_id: string;
    detail: string;
  }>;
  violations?: Array<{
    block_index: number;
    constraint: string;
    detail: string;
  }>;
  attempts: number;
  message?: string;
  question?: {
    id: string;
    prompt: string;
    choices: Array<{ id: string; label: string }>;
  };
}

/** The AI day-plan request. The board handoff adds its ordered task ids. */
export interface AiPlanRequest {
  date: string;
  planning_answer?: string;
  /**
   * Ordered task ids from the board's TODAY selection. When set, the planner
   * narrows its candidates to these tasks and treats the order as the
   * suggested sequence; absent means the planner chooses as before.
   */
  task_ids?: string[];
}

export interface AiPlanFeedback {
  action: "accept" | "reject" | "modify";
  block_index: number;
  reason?: string;
  date: string;
}
