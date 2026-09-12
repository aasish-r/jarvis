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
