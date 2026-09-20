import type { Suggestion } from "./api";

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

export interface FitnessDaysResponse {
  days: string[];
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
