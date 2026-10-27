import type { UserSettings, UserSettingsUpdate } from "../types/settings";
import { defineResource } from "./resource";

/**
 * Settings is a singleton: one row per owner at the collection URL, with no
 * list/create/delete routes.
 */
const settings = defineResource<UserSettings, never, UserSettingsUpdate>(
  "/settings",
  { singleton: true },
);

export const getSettings = settings.get;
export const updateSettings = settings.update;
