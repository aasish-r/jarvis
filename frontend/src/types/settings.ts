export interface UserSettings {
  id: string;
  push_level: number;
  show_planner_setup: boolean;
}

export interface UserSettingsUpdate {
  push_level?: number;
  show_planner_setup?: boolean;
}
