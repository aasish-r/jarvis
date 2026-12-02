/**
 * The Settings sections (#556), in rail order. Each one has its own address,
 * `/settings/<id>`; `/settings` opens the first. Links into Settings use
 * `settingsPath` so a renamed section breaks the build, not the link.
 */
export const SETTINGS_SECTIONS = [
  { id: "you", label: "You" },
  { id: "memory", label: "What Jarvis knows" },
  { id: "coach", label: "Coach" },
  { id: "notifications", label: "Notifications" },
  { id: "connections", label: "Connections" },
  { id: "wellbeing", label: "Digital wellbeing" },
] as const;

export type SettingsSectionId = (typeof SETTINGS_SECTIONS)[number]["id"];

export const DEFAULT_SETTINGS_SECTION: SettingsSectionId = "you";

export function isSettingsSectionId(
  value: string | undefined,
): value is SettingsSectionId {
  return SETTINGS_SECTIONS.some((section) => section.id === value);
}

export function settingsPath(section: SettingsSectionId): string {
  return `/settings/${section}`;
}
