import { describe, expect, it } from "vitest";
import { buildMemoryGroups } from "./memoryGroups";
import type { Memory } from "../types/memories";

function memory(overrides: Partial<Memory>): Memory {
  return {
    id: "m1",
    text: "No meetings before 10",
    category: "schedule",
    domain: "planning",
    kind: "rule",
    schedule: null,
    source: "user_stated",
    source_quote: null,
    status: "active",
    created_at: "2026-10-12T09:00:00",
    updated_at: "2026-10-12T09:00:00",
    next_occurrence: null,
    ...overrides,
  };
}

describe("buildMemoryGroups", () => {
  it("groups active memories in Used-when order and drops empty groups", () => {
    const groups = buildMemoryGroups([
      memory({ id: "p", domain: "planning" }),
      memory({ id: "e", domain: "everywhere", text: "Call me Sam" }),
      memory({ id: "f", domain: "money", status: "forgotten" }),
    ]);

    expect(groups.map((group) => group.key)).toEqual([
      "everywhere",
      "planning",
    ]);
    expect(groups[1].label).toBe("Planning");
    expect(groups[1].items[0]).toMatchObject({
      id: "p",
      text: "No meetings before 10",
      kind: "rule",
      provenance: "You told me · 12 Oct",
    });
  });

  it("never lists a private fact", () => {
    const groups = buildMemoryGroups([
      memory({ id: "secret", category: "private", kind: "private" }),
    ]);

    expect(groups).toEqual([]);
  });
});
