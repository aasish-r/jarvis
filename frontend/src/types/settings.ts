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

export interface UserSettings {
  id: string;
  push_level: number;
  show_planner_setup: boolean;
  coach_sources: ConsentSources;
}

export interface UserSettingsUpdate {
  push_level?: number;
  show_planner_setup?: boolean;
  coach_sources?: Partial<ConsentSources>;
}
