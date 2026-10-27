export type ConsentFamily =
  | "journal"
  | "calendar_timetable"
  | "activity_health"
  | "cycle";

export interface ConsentSources {
  journal: boolean;
  calendar_timetable: boolean;
  activity_health: boolean;
  cycle: boolean;
}

/** The five optional strategies (#184). Core rules are not settings. */
export type CoachMethodKey =
  | "anchor_if_then"
  | "smallest_step"
  | "obstacle_contrast"
  | "coping_plan"
  | "fresh_start";

export type CoachMethods = Record<CoachMethodKey, boolean>;

export interface UserSettings {
  id: string;
  push_level: number;
  show_planner_setup: boolean;
  coach_sources: ConsentSources;
  coach_methods: CoachMethods;
  /** Whether the Assistant may save new durable facts (#290). Facts already
   * known stay readable and forgettable when this is off. */
  memory_enabled: boolean;
}

export interface UserSettingsUpdate {
  push_level?: number;
  show_planner_setup?: boolean;
  coach_sources?: Partial<ConsentSources>;
  coach_methods?: Partial<CoachMethods>;
  memory_enabled?: boolean;
}
