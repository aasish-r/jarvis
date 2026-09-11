export interface UserSettings {
  id: string;
  push_level: number;
  enabled_widgets: string[];
  rail_collapsed_by_page: Record<string, boolean>;
  show_planner_setup: boolean;
  allow_destructive_actions: boolean;
  telegram_chat_id: string | null;
  telegram_linked: boolean;
}

export interface UserSettingsUpdate {
  push_level?: number;
  enabled_widgets?: string[];
  rail_collapsed_by_page?: Record<string, boolean>;
  show_planner_setup?: boolean;
  allow_destructive_actions?: boolean;
}

export interface Suggestion {
  id: string;
  type: string;
  body_text: string;
  parsed_data: Record<string, unknown>;
  goal_id: string | null;
  goal_name: string | null;
  input_source_id: string | null;
  created_at: string;
}

export interface JournalSaveResponse {
  input_source_id: string;
  saved_at: string;
}

export interface JournalEntry {
  input_source_id: string;
  text: string;
  date: string;
  extraction_status: string;
  saved_at: string;
}

export interface ExtractResponse {
  suggestion_count: number;
}

export interface DailyReflection {
  id: string;
  date: string;
  narrative: string;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
}

export interface WeeklyPattern {
  observation: string;
}

export interface WeeklyWellbeingCategory {
  category: string;
  active_seconds: number;
  opens: number;
}

export interface WeeklyWellbeingDistraction {
  domain: string;
  minutes: number;
}

export interface WeeklyWellbeing {
  active_minutes: number;
  by_category: WeeklyWellbeingCategory[];
  top_distractions: WeeklyWellbeingDistraction[];
}

export interface WeeklySummary {
  id: string;
  week_start: string;
  narrative: string;
  patterns: WeeklyPattern[];
  wins: string[] | null;
  promises: Array<{ text: string; source_date: string }>;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
  wellbeing_week: WeeklyWellbeing | null;
}

export interface WeeklySummaryPreview {
  week_start: string;
  week_end: string;
  narrative_preview: string;
  generated_at: string;
}

export interface MonthlyReflection {
  id: string;
  month_start: string;
  narrative: string;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
}

export interface MonthlyReflectionPreview {
  month_start: string;
  generated_at: string;
}

export type LifeArea = "work" | "personal";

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

export type Goal = GoalResponse;

export interface GoalSummary {
  id: string;
  name: string;
  life_area: LifeArea;
  status: string;
}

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
}

export type Task = TaskResponse;

export interface CommentAttachment {
  id: string;
  mime_type: string;
  width: number | null;
  height: number | null;
  size_bytes: number | null;
}

export interface Comment {
  id: string;
  task_id: string;
  body: string | null;
  source: "web" | "telegram_reply" | "telegram_ai";
  ai_confidence: number | null;
  created_at: string;
  updated_at: string;
  attachments: CommentAttachment[];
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

export type ParsedTask = ParsedTaskResponse;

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

export type EvidencePolarity = "followed" | "drifted" | "noticed";

export interface EvidenceCounts {
  followed: number;
  drifted: number;
  noticed: number;
}

export interface LearningEvidence {
  id: string;
  learning_id: string;
  user_id: string;
  input_source_id: string | null;
  occurred_on: string;
  polarity: EvidencePolarity;
  summary: string;
  quote: string | null;
  created_at: string;
}

export interface Learning {
  id: string;
  user_id: string;
  title: string;
  lesson: string;
  trigger_pattern: string | null;
  reframe: string | null;
  jarvis_reminder: string | null;
  tags: string[];
  status: string;
  evidence_counts: EvidenceCounts;
  created_at: string;
  updated_at: string;
}

export interface LearningDetail extends Learning {
  evidence: LearningEvidence[];
}

export interface LearningCreate {
  title: string;
  lesson: string;
  trigger_pattern?: string | null;
  reframe?: string | null;
  jarvis_reminder?: string | null;
  tags?: string[];
}

export type LearningPatch = Partial<LearningCreate> & {
  status?: "active" | "archived";
};

export interface LearningEvidenceCreate {
  occurred_on: string;
  polarity: EvidencePolarity;
  summary: string;
  quote?: string | null;
  input_source_id?: string | null;
}

export interface TaskInsight {
  type: string;
  severity: string;
  message: string;
  detail: string | null;
  task_id: string | null;
  date: string | null;
}

export type PageId =
  | "today"
  | "journal"
  | "learnings"
  | "goals"
  | "progress"
  | "tasks"
  | "settings"
  | "fitness"
  | "mental_health"
  | "whole_health"
  | "planner";

export interface MentalFocusHabitResponse {
  id: string;
  title: string;
  match_keywords: string[] | null;
  active: boolean;
  sort_rank: number;
  created_at: string;
  updated_at: string;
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

// ---- Fitness API types (spec §4) ----

export type CaptureSourceType = "fitness_page" | "telegram";

export type FitnessSuggestionType =
  | "meal"
  | "weight"
  | "workout"
  | "fitness_milestone";

export interface CaptureRequest {
  text: string;
  source_type: CaptureSourceType;
  date?: string; // YYYY-MM-DD
}

export interface CaptureResponse {
  input_source_id: string;
  suggestions: Suggestion[];
  saved: { table: string; id: string | null }[];
  resolution_issues: string[];
}

export interface FitnessWeightStat {
  weight_kg: number;
  change_7d: number | null;
  ma7_kg: number | null;
}

export interface FitnessKcalStat {
  consumed: number;
  target: number | null;
  deficit_today: number | null;
  deficit_week_cum: number;
  deficit_week_needed: number | null;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  fiber_g: number;
}

export interface FitnessWorkoutStat {
  minutes_today: number;
  calories_burned: number;
  exercise_names: string[];
}

export interface FitnessCheatBudget {
  meals_used: number;
  meals_limit: number;
  workouts_skipped_used: number;
  workouts_skipped_limit: number;
  week_start: string; // YYYY-MM-DD (Monday)
}

export interface FitnessMealSummary {
  id: string;
  meal_type: string;
  meal_name: string | null;
  total_kcal: number | null;
  consumed_at_time: string | null;
  ingredient_count: number;
  is_cheat_meal: boolean;
  is_skipped: boolean;
}

export interface FitnessWorkoutItem {
  id: string;
  log_type: string;
  exercise_name: string | null;
  duration_minutes: number | null;
  calories_burned: number | null;
  calorie_source: string | null;
  notes: string | null;
  source_kind?: string;
  source_label?: string | null;
  started_at?: string | null;
}

export interface FitnessActivity {
  steps: number;
  active_calories_burned?: number | null;
  source_label: string | null;
}

export interface FitnessDashboard {
  date: string;
  weight: FitnessWeightStat | null;
  kcal: FitnessKcalStat;
  workout: FitnessWorkoutStat | null;
  activity_burn?: number | null;
  cheat_budget: FitnessCheatBudget;
  meals: FitnessMealSummary[];
  workouts: FitnessWorkoutItem[];
  activity?: FitnessActivity | null;
}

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

export interface FitnessLogUpdate {
  date?: string;
  log_type?: string;
  exercise_name?: string | null;
  duration_minutes?: number | null;
  value?: number | null;
  unit?: string | null;
  is_milestone?: boolean;
  calories_burned?: number | null;
  notes?: string | null;
}

export interface NutritionLogUpdate {
  date?: string;
  meal_type?: string;
  description?: string;
  meal_name?: string | null;
  consumed_at_time?: string | null;
  total_kcal?: number | null;
  total_protein_g?: number | null;
  total_carbs_g?: number | null;
  total_fat_g?: number | null;
  total_fiber_g?: number | null;
  is_cheat_meal?: boolean;
  notes?: string | null;
}

export type WeightWindow = "30d" | "90d" | "1y";
export interface WeightPoint {
  date: string;
  weight_kg: number;
  ma7: number | null;
}
export interface WeightSeries {
  window: WeightWindow;
  points: WeightPoint[];
}

export type KcalWindow = "7d" | "30d" | "90d";
export interface KcalPoint {
  date: string;
  kcal: number;
  target: number | null;
  deficit_day: number | null;
  deficit_cum: number;
}
export interface KcalSeries {
  window: KcalWindow;
  points: KcalPoint[];
}

export type DeficitWindow = "7d" | "30d" | "90d";

export interface DeficitPoint {
  date: string;
  diet_savings: number;
  diet_surplus: number;
  workout_burn: number;
  net_deficit: number;
  is_empty_day: boolean;
}

export interface DeficitSummary {
  total_kcal: number;
  fat_kg: number | null;
  from_diet: number;
  from_workouts: number;
}

export interface DeficitSeries {
  window: DeficitWindow;
  summary: DeficitSummary;
  points: DeficitPoint[];
}

export interface HeatmapDay {
  date: string;
  duration_minutes: number;
  exercise_names: string[];
}
export interface HeatmapWeek {
  iso_week: string;
  days: HeatmapDay[];
}
export interface WorkoutHeatmapResponse {
  weeks: HeatmapWeek[];
}

export interface MealIngredient {
  id?: string;
  food_item_id: string | null;
  raw_text: string;
  name: string;
  qty: number;
  unit: string;
  grams_equivalent: number | null;
  kcal: number;
  protein_g: number | null;
  carbs_g: number | null;
  fat_g: number | null;
  fiber_g: number | null;
  confidence: "high" | "medium" | "low";
  source: "seed" | "usda" | "llm" | "user" | "unresolved";
  user_edited?: boolean;
}

export interface NutritionLogWithIngredients {
  id: string;
  date: string;
  meal_type: string;
  meal_name: string | null;
  consumed_at_time: string | null;
  total_kcal: number | null;
  total_protein_g: number | null;
  total_carbs_g: number | null;
  total_fat_g: number | null;
  total_fiber_g: number | null;
  prepared_total_g: number | null;
  consumed_g: number | null;
  is_cheat_meal: boolean;
  is_skipped: boolean;
  ingredients: MealIngredient[];
}

export interface MealsResponse {
  meals: NutritionLogWithIngredients[];
}

export interface PatchMealRequest {
  meal_name?: string | null;
  is_cheat_meal?: boolean;
  consumed_at_time?: string | null;
  total_kcal?: number | null;
  ingredients?: MealIngredient[];
  prepared_total_g?: number | null;
  consumed_g?: number | null;
}

export interface NutritionSkipCreate {
  date: string;
  meal_type: "breakfast" | "lunch" | "dinner";
}

export type MilestoneKind = "workout" | "event";
export interface FitnessMilestone {
  id: string;
  kind: MilestoneKind;
  date: string;
  title: string;
  detail: string | null;
  source: string | null;
}
export interface MilestonesResponse {
  milestones: FitnessMilestone[];
}

export interface FoodItem {
  id: string;
  name: string;
  serving_weight_g: number | null;
  kcal_per_100g: number;
  protein_g_per_100g: number | null;
  carbs_g_per_100g: number | null;
  fat_g_per_100g: number | null;
  fiber_g_per_100g: number | null;
  source: "seed" | "usda" | "llm" | "user";
  confidence: "high" | "medium" | "low";
  created_by: string | null;
}
export interface FoodsSearchResponse {
  items: FoodItem[];
}
export interface UserCorrectionRequest {
  name: string;
  kcal_per_100g: number;
  protein_g_per_100g?: number | null;
  carbs_g_per_100g?: number | null;
  fat_g_per_100g?: number | null;
  fiber_g_per_100g?: number | null;
}

export interface UnitConversionCreate {
  food_name: string;
  unit: string;
  qty: number;
  grams_total: number;
}

export interface UnitConversionResponse {
  id: string;
  food_name: string;
  unit: string;
  grams_per_unit: number;
  created_at: string;
  updated_at: string;
}

export interface WeightLog {
  id: string;
  date: string;
  weight_kg: number;
  notes: string | null;
  status: "pending_review" | "confirmed";
}

export interface UserProfile {
  user_id: string;
  sex_at_birth: "male" | "female" | "other" | null;
  birth_year: number | null;
  height_cm: number | null;
  primary_goal_id: string | null;
  weekly_cheat_meals_limit: number;
  weekly_cheat_workouts_limit: number;
  is_complete: boolean;
}

export interface ApiError {
  error:
    | "profile_incomplete"
    | "weight_log_conflict"
    | "food_not_found"
    | "extraction_failed"
    | "api_unavailable"
    | "validation_error";
  message: string;
  details?: Record<string, unknown>;
}

export type BoardStatus =
  | "pending_review"
  | "confirmed"
  | "scheduled"
  | "in_progress"
  | "done"
  | "skipped";

export interface BoardTasks {
  pending_review: Task[];
  confirmed: Task[];
  scheduled: Task[];
  in_progress: Task[];
  done: Task[];
  skipped: Task[];
}

// ---- Guidelines API types ----

export type GuidelineStatus = "active" | "archived";

export interface Guideline {
  id: string;
  user_id: string;
  kind: string;
  text: string;
  is_hard: boolean;
  dow_mask: string;
  status: GuidelineStatus;
  params: { kind: "generic"; text: string };
  created_at: string;
  updated_at: string;
}

export interface GuidelineCreate {
  text: string;
  is_hard?: boolean;
  dow_mask?: string;
}

export interface GuidelinePatch {
  text?: string;
  is_hard?: boolean;
  dow_mask?: string;
  status?: GuidelineStatus;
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

export type PlannerTaskSummary = TaskSummaryOut;

export interface TimeBlockOut {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string | null;
  block_type: "task" | "focus" | "break" | "personal" | "meeting";
  source: "manual" | "ai" | "telegram";
  status: "planned" | "in_progress" | "done" | "missed" | "cancelled";
  effort_category: string | null;
  life_area?: LifeArea;
  notes: string | null;
  goal?: GoalSummary | null;
  tasks: PlannerTaskSummary[];
  reality?: RealityBlock | null;
  feedback?: SessionFeedbackOut | null;
}

export type SessionMissedReason =
  | "tired"
  | "interrupted"
  | "avoiding"
  | "unclear_what_to_do"
  | "chose_something_else";

export type PlannerTimeBlock = TimeBlockOut;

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
  scheduled_blocks: PlannerTimeBlock[];
  gcal_events: GCalEvent[];
  unscheduled_tasks: PlannerTaskSummary[];
  guidelines: GuidelineProgress[];
  digital_wellbeing: PlannerDigitalWellbeing;
}

export interface SlotCreateRequest {
  title?: string | null;
  block_type: "task" | "focus" | "break" | "personal" | "meeting";
  source?: "manual" | "ai" | "telegram";
  starts_at: string;
  ends_at: string;
  life_area?: LifeArea;
  effort_category?:
    | "deep_work"
    | "errand"
    | "admin"
    | "creative"
    | "social"
    | "exercise"
    | null;
  notes?: string | null;
  task_ids?: string[];
  goal_id?: string | null;
}

export interface SlotUpdateRequest {
  title?: string | null;
  starts_at?: string | null;
  ends_at?: string | null;
  block_type?: "task" | "focus" | "break" | "personal" | "meeting" | null;
  life_area?: LifeArea;
  effort_category?:
    | "deep_work"
    | "errand"
    | "admin"
    | "creative"
    | "social"
    | "exercise"
    | null;
  notes?: string | null;
  task_ids?: string[] | null;
  goal_id?: string | null;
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
  question?: { id: string; prompt: string; choices: Array<{ id: string; label: string }> };
}

export interface AiPlanFeedback {
  action: "accept" | "reject" | "modify";
  block_index: number;
  reason?: string;
  date: string;
}

export interface ConversationAction {
  id: string;
  capability_name: string;
  label: string;
  status: "applied" | "undone" | string;
  undoable: boolean;
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  view_references?: ViewReference[];
  actions?: ConversationAction[];
  created_at: string;
}

export interface ViewReference {
  component_id: string;
  title: string;
  params: Record<string, unknown>;
}

export interface Conversation {
  id: string;
  status: string;
  messages: ConversationMessage[];
}

export type ConversationEvent =
  | { type: "thinking" }
  | { type: "token"; text: string }
  | { type: "view"; view: ViewReference }
  | { type: "confirmation"; view: ViewReference; pending_action_id: string }
  | { type: "done"; message_id: string }
  | { type: "error"; message: string };

export interface Limitation {
  id: string;
  intent: string;
  normalized_intent: string;
  capability_key: string | null;
  count: number;
  status: string;
  first_seen_at: string;
  last_seen_at: string;
  closed_at: string | null;
}
