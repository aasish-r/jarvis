import type { QueryClient, QueryKey } from "@tanstack/react-query";

/**
 * Server-declared data effects.
 *
 * A write declares the resources it dirtied as ``resource`` or
 * ``resource:identity`` tokens. The server never knows a query key; this module
 * is the single place that maps a resource to the keys it owns. Components and
 * hooks stop hand-writing invalidation and rely on the declaration instead.
 */
type KeyFactory = (identity?: string) => QueryKey[];

export const EFFECT_RESOURCES: Record<string, KeyFactory> = {
  dayPlan: (id) => (id ? [["dayPlan", id]] : [["dayPlan"]]),
  momentum: (id) => (id ? [["momentum", id]] : [["momentum"]]),
  tasks: () => [["weekTasks"], ["backlog"], ["openTasks"], ["insights"]],
  goals: () => [["goals"]],
  ideas: () => [["ideas"], ["ideaLists"]],
  progress: () => [["progress", "transformation-calendar"]],
  fitness: () => [["fitness"]],
  suggestions: () => [
    ["suggestions"],
    ["suggestionsCount"],
    ["planningSuggestions"],
  ],
  journal: () => [
    ["journal-reflections"],
    ["weekly-summary", "history"],
    ["monthly-reflections", "history"],
    ["entryDates"],
  ],
  conversation: () => [["conversation"]],
  health: () => [["health"], ["health-connect"]],
  wellbeing: () => [["wellbeing"]],
  notifications: () => [["notificationInbox"], ["notifications", "channels"]],
  gcal: () => [["gcal"]],
  settings: () => [["settings"]],
  profile: () => [["profile"]],
  learnings: () => [["learnings"], ["learning"]],
  guidelines: () => [["guidelines", "active"]],
  limitations: () => [["limitations", "open"]],
  mental: () => [["mental"]],
};

/** Split a comma-separated header value into clean tokens. */
export function parseEffects(raw: string | null | undefined): string[] {
  if (!raw) return [];
  return raw
    .split(",")
    .map((token) => token.trim())
    .filter(Boolean);
}

/**
 * Invalidate every key owned by the given effect tokens. Unknown resources are
 * ignored so an older client can tolerate a newer server.
 */
export function applyEffects(
  queryClient: QueryClient,
  tokens: string[],
): Promise<void> {
  const keys: QueryKey[] = [];
  for (const token of tokens) {
    const [resource, ...rest] = token.split(":");
    const factory = EFFECT_RESOURCES[resource];
    if (!factory) continue;
    const identity = rest.length ? rest.join(":") : undefined;
    keys.push(...factory(identity));
  }
  return Promise.all(
    keys.map((queryKey) => queryClient.invalidateQueries({ queryKey })),
  ).then(() => undefined);
}
