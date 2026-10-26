import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { applyEffects, parseEffects } from "../../lib/effects";
import { queryKeys } from "../../lib/queryKeys";

describe("parseEffects", () => {
  it("splits, trims, and drops empties", () => {
    expect(parseEffects("dayPlan:2026-09-16, tasks ,, goals")).toEqual([
      "dayPlan:2026-09-16",
      "tasks",
      "goals",
    ]);
  });

  it("returns [] for missing values", () => {
    expect(parseEffects(null)).toEqual([]);
    expect(parseEffects(undefined)).toEqual([]);
    expect(parseEffects("")).toEqual([]);
  });
});

describe("applyEffects", () => {
  it("maps an identity to the exact key and a resource to its namespaces", async () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    await applyEffects(client, ["dayPlan:2026-09-16", "tasks"]);
    const keys = spy.mock.calls.map(
      ([arg]) => (arg as { queryKey: unknown[] }).queryKey,
    );
    expect(keys).toContainEqual(["dayPlan", "2026-09-16"]);
    expect(keys).toContainEqual(["backlog"]);
    expect(keys).toContainEqual(["openTasks"]);
    expect(keys).toContainEqual(["board"]);
  });

  it("invalidates the whole namespace when no identity is given", async () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    await applyEffects(client, ["dayPlan"]);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["dayPlan"] });
  });

  it("ignores unknown resources", async () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    await applyEffects(client, ["nope", "dayPlan:2026-09-16"]);
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("invalidates the ProgressCalendar per-date families through their resources", async () => {
    const client = new QueryClient();
    const learningKey = queryKeys.learnings.evidenceByDate("2026-09-16");
    const tasksKey = queryKeys.tasks.completedByDate("2026-09-16");
    const goalProgressKey = queryKeys.goalProgress("2026-09-16", ["g1"]);
    client.setQueryData(learningKey, []);
    client.setQueryData(tasksKey, []);
    client.setQueryData(goalProgressKey, []);

    await applyEffects(client, ["learnings", "tasks", "progress"]);

    expect(client.getQueryState(learningKey)?.isInvalidated).toBe(true);
    expect(client.getQueryState(tasksKey)?.isInvalidated).toBe(true);
    expect(client.getQueryState(goalProgressKey)?.isInvalidated).toBe(true);
  });

  it("refreshes the goal week and progress reads on a task write", async () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    await applyEffects(client, ["tasks"]);
    const keys = spy.mock.calls.map(
      ([arg]) => (arg as { queryKey: unknown[] }).queryKey,
    );
    // A task write can be a commitment tick, so the Goals card's week read and
    // the Progress calendar must reconcile with it.
    expect(keys).toContainEqual(queryKeys.goals());
    expect(keys).toContainEqual(queryKeys.progress.transformationCalendar());
    expect(keys).toContainEqual(queryKeys.goalProgress());
  });

  it("refreshes the progress reads on a goal write", async () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    await applyEffects(client, ["goals"]);
    const keys = spy.mock.calls.map(
      ([arg]) => (arg as { queryKey: unknown[] }).queryKey,
    );
    expect(keys).toContainEqual(queryKeys.goals());
    expect(keys).toContainEqual(queryKeys.progress.transformationCalendar());
    expect(keys).toContainEqual(queryKeys.goalProgress());
  });
});
