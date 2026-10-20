import type { QueryClient, QueryKey } from "@tanstack/react-query";
import { queryKeys } from "./queryKeys";

/**
 * Server-declared data effects.
 *
 * A write declares the resources it dirtied as ``resource`` or
 * ``resource:identity`` tokens. The server never knows a query key; this module
 * is the single place that maps a resource to the keys it owns. Components and
 * hooks stop hand-writing invalidation and rely on the declaration instead.
 *
 * Keys come from the typed factories in `lib/queryKeys.ts`, so a resource and
 * the keys it invalidates can never drift apart.
 */
type KeyFactory = (identity?: string) => QueryKey[];

export const EFFECT_RESOURCES: Record<string, KeyFactory> = {
  dayPlan: (id) => (id ? [queryKeys.dayPlan(id)] : [queryKeys.dayPlan()]),
  momentum: (id) =>
    id ? [queryKeys.momentum(id)] : [queryKeys.momentum()],
  tasks: () => [
    queryKeys.tasks.weekTasks(),
    queryKeys.tasks.backlog(),
    queryKeys.tasks.openTasks(),
    queryKeys.tasks.insights(),
    queryKeys.tasks.board(),
    queryKeys.tasks.completedByDate(),
  ],
  goals: () => [queryKeys.goals()],
  notes: () => [
    queryKeys.notes.list(),
    queryKeys.notes.lists(),
    queryKeys.notes.tags(),
  ],
  progress: () => [
    queryKeys.progress.transformationCalendar(),
    queryKeys.goalProgress(),
  ],
  fitness: () => [queryKeys.fitness.all()],
  suggestions: () => [
    queryKeys.suggestions.list(),
    queryKeys.suggestions.count(),
    queryKeys.suggestions.planning(),
  ],
  journal: () => [
    queryKeys.journal.reflections(),
    queryKeys.journal.weeklySummaries(),
    queryKeys.journal.monthlyReflections(),
    queryKeys.journal.entryDates(),
  ],
  conversation: () => [queryKeys.conversation()],
  health: () => [queryKeys.health.all(), queryKeys.health.connect()],
  wellbeing: () => [queryKeys.wellbeing.all()],
  notifications: () => [
    queryKeys.notifications.inbox(),
    queryKeys.notifications.channels(),
  ],
  gcal: () => [queryKeys.gcal.all()],
  settings: () => [queryKeys.settings()],
  profile: () => [queryKeys.profile()],
  learnings: () => [
    queryKeys.learnings.list(),
    queryKeys.learnings.detail(),
  ],
  guidelines: () => [queryKeys.guidelines()],
  limitations: () => [queryKeys.limitations()],
  mental: () => [queryKeys.mental.all()],
  // The coach's own reads. A disposition or digest answer declares `coaching`,
  // which invalidates the day line, the review and the plan-vs-actual together
  // so no two surfaces can disagree about the same day.
  coaching: () => [
    queryKeys.coaching.dayLine(),
    queryKeys.coaching.dayReview(),
    queryKeys.coaching.planVsActual(),
    queryKeys.coaching.digest(),
    queryKeys.coaching.weeklyReview(),
    queryKeys.coaching.deviceToday(),
    queryKeys.coaching.preferences(),
    queryKeys.coaching.calibration(),
  ],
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
