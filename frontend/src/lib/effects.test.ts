import type { QueryKey } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { EFFECT_RESOURCES, type EffectResourceToken } from "./effects";
import { queryKeys } from "./queryKeys";

/**
 * Regression invariant for the effect -> query-key seam.
 *
 * The server only knows resources; this module is the single place that maps a
 * resource to the query keys it invalidates, and those keys must come from the
 * typed factories in `lib/queryKeys.ts`. The golden map below pins both the
 * resource set and the exact key shapes, so:
 *
 *   - adding a resource to EFFECT_RESOURCES without a factory fails `covers`;
 *   - renaming or reshaping a key fails `invalidates` on the golden diff;
 *   - deleting a factory that effects.ts still references fails `typecheck`.
 */

const EXPECTED: Record<EffectResourceToken, QueryKey[]> = {
  dayPlan: [["dayPlan"]],
  momentum: [["momentum"]],
  tasks: [
    ["weekTasks"],
    ["backlog"],
    ["openTasks"],
    ["insights"],
    ["board"],
    ["tasks", "whiteboard"],
    ["tasks"],
    ["tasks", "detail"],
    // A quota log is an ordinary task create, so the week summary's derived
    // quota cards reconcile from the same `tasks` effect as the board.
    ["tasks", "quotas"],
    // A task write can be a commitment tick, so the goal week read and the
    // Progress calendar/day detail must reconcile with it.
    ["goals"],
    ["progress", "transformation-calendar"],
    ["progress", "goal-history"],
    ["goal-progress"],
  ],
  goals: [
    ["goals"],
    ["health", "page"],
    ["progress", "transformation-calendar"],
    ["progress", "goal-history"],
    ["goal-progress"],
  ],
  notes: [["notes"], ["noteLists"], ["noteTags"]],
  progress: [
    ["progress", "transformation-calendar"],
    ["progress", "goal-history"],
    ["goal-progress"],
  ],
  fitness: [["fitness"], ["health", "page"]],
  sleep: [["health", "page"]],
  // Money's single effect token invalidates the whole ledger family: overview,
  // accounts, bills, settings, transactions, trends and task budgets.
  finance: [["finance"]],
  suggestions: [["suggestions"], ["suggestionsCount"], ["planningSuggestions"]],
  journal: [
    ["journal-reflections"],
    ["weekly-summary", "history"],
    ["monthly-reflections", "history"],
    ["entryDates"],
  ],
  conversation: [["conversation"]],
  health: [["health"], ["health-connect"]],
  wellbeing: [["wellbeing"]],
  notifications: [["notificationInbox"], ["notifications", "channels"]],
  gcal: [["gcal"]],
  settings: [["settings"], ["health", "page"]],
  profiles: [["profiles"]],
  memory: [["memories"]],
  mental: [["mental"]],
  coaching: [
    ["coaching", "day-line"],
    ["coaching", "plan-vs-actual"],
    ["coaching", "digest"],
    ["coaching", "review"],
    ["coaching", "device-today"],
    ["coaching", "preferences"],
  ],
};

/**
 * Resources whose query-key factory is named differently from the wire token.
 * The backend token is the singular resource (`memory`), while the client reads
 * the fact list from the plural `queryKeys.memories()` factory.
 */
const FACTORY_NAMES: Partial<
  Record<EffectResourceToken, keyof typeof queryKeys>
> = {
  // Sleep has no key family of its own; its reader is the Health page (#555).
  sleep: "health",
  memory: "memories",
};

describe("effect -> query key mapping", () => {
  it("covers exactly the resources in EFFECT_RESOURCES", () => {
    expect(Object.keys(EFFECT_RESOURCES).sort()).toEqual(
      Object.keys(EXPECTED).sort(),
    );
  });

  it("gives every resource a typed factory in queryKeys", () => {
    for (const resource of Object.keys(EFFECT_RESOURCES)) {
      const factoryName =
        FACTORY_NAMES[resource as EffectResourceToken] ?? resource;
      expect(
        queryKeys,
        `queryKeys is missing a factory for '${resource}'`,
      ).toHaveProperty(factoryName);
    }
  });

  it("invalidates exactly the documented keys", () => {
    for (const resource of Object.keys(EXPECTED) as EffectResourceToken[]) {
      const expected = EXPECTED[resource];
      const factory = EFFECT_RESOURCES[resource];
      expect(factory, `no factory for '${resource}'`).toBeTypeOf("function");
      expect(factory(undefined), `keys for '${resource}'`).toEqual(expected);
      expect(factory(undefined).length).toBeGreaterThan(0);
    }
  });

  it("threads the identity through the identity-bearing resources", () => {
    expect(EFFECT_RESOURCES.dayPlan("2026-09-16")).toEqual([
      ["dayPlan", "2026-09-16"],
    ]);
    expect(EFFECT_RESOURCES.momentum("2026-09-16")).toEqual([
      ["momentum", "2026-09-16"],
    ]);
  });
});
