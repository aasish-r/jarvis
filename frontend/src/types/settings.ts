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
