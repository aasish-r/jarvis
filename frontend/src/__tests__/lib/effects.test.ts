import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { applyEffects, parseEffects } from "../../lib/effects";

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
});
