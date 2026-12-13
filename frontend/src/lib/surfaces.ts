import type {
  SurfaceEntry,
  SurfaceName,
  SurfaceScreens,
} from "../types/settings";

/**
 * The views that fetch their own data, so they can live on a surface (#573).
 * Mirrors `SURFACE_VIEW_IDS` in `backend/app/domains/settings/surfaces.py`, which
 * rejects any other id with a 422. Keep the two lists in step.
 */
export const ADDABLE_VIEW_IDS: readonly string[] = [
  "tasks.whiteboard",
  "planner.dayCalendar",
  "fitness.weight_trend",
];

export function isAddableView(viewId: string): boolean {
  return ADDABLE_VIEW_IDS.includes(viewId);
}

/** How many views one screen holds before the next view opens a new screen. */
export const SCREEN_CAPACITY = 2;

/**
 * How a surface's screens read to the owner. Home's screen 1 is Today (not
 * stored), so its first stored screen is "screen 2"; Health's first is 1.
 */
export const SURFACE_META: Record<
  SurfaceName,
  { label: string; firstStoredScreen: number }
> = {
  home: { label: "Home", firstStoredScreen: 2 },
  health: { label: "Health", firstStoredScreen: 1 },
};

export function hasView(screens: SurfaceScreens, viewId: string): boolean {
  return screens.some((screen) =>
    screen.some((entry) => entry.view_id === viewId),
  );
}

/**
 * Put `entry` on the first screen with room, opening a new screen when every
 * screen is full. Adding a view that is already there changes nothing.
 */
export function addToScreens(
  screens: SurfaceScreens,
  entry: SurfaceEntry,
): { screens: SurfaceScreens; screenIndex: number } {
  const existing = screens.findIndex((screen) =>
    screen.some((item) => item.view_id === entry.view_id),
  );
  if (existing !== -1) return { screens, screenIndex: existing };
  const open = screens.findIndex((screen) => screen.length < SCREEN_CAPACITY);
  if (open === -1) {
    return { screens: [...screens, [entry]], screenIndex: screens.length };
  }
  return {
    screens: screens.map((screen, index) =>
      index === open ? [...screen, entry] : screen,
    ),
    screenIndex: open,
  };
}

/** Remove a view; a screen left empty disappears. */
export function removeFromScreens(
  screens: SurfaceScreens,
  viewId: string,
): SurfaceScreens {
  return screens
    .map((screen) => screen.filter((entry) => entry.view_id !== viewId))
    .filter((screen) => screen.length > 0);
}
