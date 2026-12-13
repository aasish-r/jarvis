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

/** The places an owner can add views to (`UserSettings.surfaces`, #573). */
export type SurfaceName = "home" | "health";

/** One added view: a self-fetching view id and the props it opens with. */
export interface SurfaceEntry {
  view_id: string;
  props: Record<string, unknown>;
}

/** A surface is a list of screens; a screen is an ordered list of views. */
export type SurfaceScreens = SurfaceEntry[][];

export type Surfaces = Record<SurfaceName, SurfaceScreens>;

export interface UserSettings {
  id: string;
  push_level: number;
  show_planner_setup: boolean;
  coach_sources: ConsentSources;
  coach_methods: CoachMethods;
  /** Whether the Assistant may save new durable facts (#290). Facts already
   * known stay readable and forgettable when this is off. */
  memory_enabled: boolean;
  /** Views the owner added to Home and Health; see `hooks/useSurface.ts`. */
  surfaces: Surfaces;
}

export interface UserSettingsUpdate {
  push_level?: number;
  show_planner_setup?: boolean;
  coach_sources?: Partial<ConsentSources>;
  coach_methods?: Partial<CoachMethods>;
  memory_enabled?: boolean;
  /** Only the surfaces sent are replaced; each is the whole list of screens. */
  surfaces?: Partial<Surfaces>;
}
