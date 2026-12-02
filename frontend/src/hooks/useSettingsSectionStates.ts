import { useQuery } from "@tanstack/react-query";
import { listChannels } from "../api/notifications";
import { COACH_METHODS, PUSH_LEVELS } from "../lib/coachMethods";
import { queryKeys } from "../lib/queryKeys";
import type { SettingsSectionId } from "../lib/settingsSections";
import { useGCalConnection } from "./useGCalConnection";
import { useMemories } from "./useMemories";
import { useProfile } from "./useProfile";
import { useSettings } from "./useSettings";
import { useWellbeingPanel } from "./useWellbeingPanel";

/** One state line per Settings section; a missing key means "not loaded yet". */
export type SettingsSectionStates = Partial<Record<SettingsSectionId, string>>;

/**
 * The rail's one-line state per section (#556), read from the queries the
 * panels already run — no endpoints of its own. A line stays absent until its
 * data has loaded, so the rail never waits on (or flashes) a loading state.
 */
export function useSettingsSectionStates(): SettingsSectionStates {
  const { profile } = useProfile();
  const { total, enabled, loading: memoriesLoading, isError } = useMemories();
  const { settings } = useSettings();
  const channels = useQuery({
    queryKey: queryKeys.notifications.channels(),
    queryFn: listChannels,
  });
  const gcal = useGCalConnection();
  const { webDomains, androidApps, domainsLoaded } = useWellbeingPanel();

  const states: SettingsSectionStates = {};

  if (profile) {
    states.you = profile.is_complete ? "Profile set up" : "Not set up";
  }
  if (!memoriesLoading && !isError) {
    states.memory = `${total} ${total === 1 ? "thing" : "things"} · Learning ${
      enabled ? "on" : "off"
    }`;
  }
  if (settings) {
    const on = COACH_METHODS.filter(
      (method) => settings.coach_methods[method.key],
    ).length;
    const level = PUSH_LEVELS.find((l) => l.value === settings.push_level);
    states.coach = `${on} of ${COACH_METHODS.length} methods${
      level ? ` · ${level.label}` : ""
    }`;
  }
  if (channels.data) {
    // Every channel Jarvis can reach counts: browsers and the Android app.
    const reachable = channels.data.length;
    states.notifications =
      reachable === 0
        ? "Push off"
        : `Push on · ${reachable} ${reachable === 1 ? "device" : "devices"}`;
  }
  if (gcal.data) {
    states.connections =
      gcal.data.status === "active"
        ? (gcal.data.email ?? "Google Calendar connected")
        : "Not connected";
  }
  if (domainsLoaded) {
    states.wellbeing = `Tracking ${webDomains.length + androidApps.length}`;
  }
  return states;
}
