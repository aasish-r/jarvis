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

export const EFFECT_RESOURCES = {
  dayPlan: (id) => (id ? [queryKeys.dayPlan(id)] : [queryKeys.dayPlan()]),
  momentum: (id) => (id ? [queryKeys.momentum(id)] : [queryKeys.momentum()]),
  tasks: () => [
    queryKeys.tasks.weekTasks(),
    queryKeys.tasks.backlog(),
    queryKeys.tasks.openTasks(),
    queryKeys.tasks.insights(),
    queryKeys.tasks.board(),
    queryKeys.tasks.whiteboard(),
    queryKeys.tasks.completedByDate(),
    queryKeys.tasks.detail(),
    // A quota log is an ordinary task create, so the week summary's derived
    // cards refresh from the same `tasks` effect that refreshes the board.
    queryKeys.tasks.quotas(),
    // A task write can be a commitment tick, so the goal week read and the
    // Goals page's history would otherwise disagree with Today.
    queryKeys.goals(),
    queryKeys.progress.goalHistory(),
  ],
  goals: () => [
    queryKeys.goals(),
    // A goal with a measure leads the Health page and draws its target (#555).
    queryKeys.health.page(),
    queryKeys.progress.goalHistory(),
  ],
  notes: () => [
    queryKeys.notes.list(),
    queryKeys.notes.lists(),
    queryKeys.notes.tags(),
  ],
  progress: () => [queryKeys.progress.goalHistory()],
  // Weigh-ins, meals and workouts are Health cards (#555).
  fitness: () => [queryKeys.fitness.all(), queryKeys.health.page()],
  // Sleep's only cached reader is the Health page's Sleep card (#555).
  sleep: () => [queryKeys.health.page()],
  // Money (#325): every finance write dirties the ledger, so one resource
  // reconciles the overview, trend series, accounts and any task-budget read.
  finance: () => [queryKeys.finance.all()],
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
    // The margin's notes: Jarvis settling a note from the rail updates them.
    ["journal-margin"],
  ],
  conversation: () => [queryKeys.conversation()],
  health: () => [queryKeys.health.all(), queryKeys.health.connect()],
  wellbeing: () => [queryKeys.wellbeing.all()],
  notifications: () => [
    queryKeys.notifications.inbox(),
    queryKeys.notifications.channels(),
  ],
  gcal: () => [queryKeys.gcal.all()],
  // Pin to top / Hide live on settings (#555).
  settings: () => [queryKeys.settings(), queryKeys.health.page()],
  // The backend token is `profiles` (plural), emitted by the profiles service.
  profiles: () => [queryKeys.profiles()],
  // The backend token is `memory` (singular, the resource a write dirties).
  // A memory write also refreshes the Conversation: its "Saved under …"
  // markers read the memory's current group and whether it is still active
  // (#556), and ambient Pane writes do not refetch the thread themselves.
  memory: () => [queryKeys.memories(), queryKeys.conversation()],
  mental: () => [queryKeys.mental.all()],
  // The coach's own reads. A digest or weekly-review answer declares
  // `coaching`, which invalidates the day line and the plan-vs-actual together
  // so no two surfaces can disagree about the same day.
  coaching: () => [
    queryKeys.coaching.dayLine(),
    queryKeys.coaching.planVsActual(),
    queryKeys.coaching.digest(),
    queryKeys.coaching.weeklyReview(),
    queryKeys.coaching.deviceToday(),
    queryKeys.coaching.preferences(),
  ],
} as const satisfies Record<string, KeyFactory>;

/**
 * Every resource this client knows how to reconcile. Derived from the map so a
 * typo in a declaration is a type error instead of a silently ignored token.
 */
export type EffectResourceToken = keyof typeof EFFECT_RESOURCES;

/**
 * Backend effect tokens this client deliberately does not map. Each is fetched
 * imperatively (or not fetched at all), so there is no React Query cache to
 * invalidate. Listing them here keeps the omission explicit and testable
 * against `backend/app/core/effects.py` (see
 * `__tests__/lib/effectResourcesContract.test.ts`).
 */
export const UNMAPPED_EFFECT_RESOURCES = {
  comments: "Fetched imperatively by CommentThread; no React Query cache.",
  events: "Fetched imperatively by useTaskDetailModal; no React Query cache.",
  timetable: "No React Query reader; the planner only fetches day plans.",
} as const satisfies Record<string, string>;

export type UnmappedEffectResourceToken =
  keyof typeof UNMAPPED_EFFECT_RESOURCES;

/**
 * Mapped resources with no server-side counterpart. The Conversation cache is
 * client-owned: conversation writes do not emit an effect token, so the client
 * refreshes it itself.
 */
export const CLIENT_ONLY_EFFECT_RESOURCES = {
  conversation:
    "Client-owned Conversation cache; conversation writes declare no effect.",
} as const satisfies Record<string, string>;

export type ClientOnlyEffectResourceToken =
  keyof typeof CLIENT_ONLY_EFFECT_RESOURCES;

/** A resource plus an optional identity, the typed form of a wire token. */
export interface EffectDeclaration {
  resource: EffectResourceToken;
  identity?: string;
}

/** Render a declaration as the `resource[:identity]` token the server uses. */
export function effectToken({ resource, identity }: EffectDeclaration): string {
  return identity ? `${resource}:${identity}` : resource;
}

/** Whether `value` is a resource this client can reconcile. */
export function isEffectResourceToken(
  value: string,
): value is EffectResourceToken {
  return Object.prototype.hasOwnProperty.call(EFFECT_RESOURCES, value);
}

/** A server token (untrusted) or a typed client declaration. */
export type EffectInput = string | EffectDeclaration;

function inputToken(input: EffectInput): string {
  return typeof input === "string" ? input : effectToken(input);
}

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
 * ignored so an older client can tolerate a newer server. Callers may pass raw
 * wire tokens or typed declarations; both go through the same map.
 */
export function applyEffects(
  queryClient: QueryClient,
  effects: readonly EffectInput[],
): Promise<void> {
  const keys: QueryKey[] = [];
  for (const effect of effects) {
    const token = inputToken(effect);
    const [resource, ...rest] = token.split(":");
    if (!isEffectResourceToken(resource)) continue;
    const factory: KeyFactory = EFFECT_RESOURCES[resource];
    const identity = rest.length ? rest.join(":") : undefined;
    keys.push(...factory(identity));
  }
  return Promise.all(
    keys.map((queryKey) => queryClient.invalidateQueries({ queryKey })),
  ).then(() => undefined);
}
