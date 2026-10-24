import { describe, expect, it } from "vitest";
import type { BoardSuggestion } from "../api/coaching";
import { suggestionAccept } from "./boardSuggestion";

function suggestion(overrides: Partial<BoardSuggestion> = {}): BoardSuggestion {
  return {
    id: "sug-1",
    title: "Decide whether 'Review the diff' still belongs today",
    reason: "carried 3 days",
    kind: "carried",
    task_title: "Review the diff",
    task_id: "task-1",
    ...overrides,
  };
}

describe("suggestionAccept", () => {
  it("keeps a carried card on today", () => {
    const accept = suggestionAccept(suggestion({ kind: "carried" }));

    expect(accept).not.toBeNull();
    expect(accept?.action).toBe("place_today");
    expect(accept?.label).toBe("Keep it today");
    expect(accept?.done("Review the diff")).toBe(
      'Kept "Review the diff" on today.',
    );
  });

  it("puts a quick win on today", () => {
    const accept = suggestionAccept(
      suggestion({
        kind: "quick_win",
        title: "Knock out 'Buy stamps' (10 min)",
        task_title: "Buy stamps",
      }),
    );

    expect(accept?.action).toBe("place_today");
    expect(accept?.label).toBe("Add to today");
    expect(accept?.done("Buy stamps")).toBe('Added "Buy stamps" to today.');
  });

  it.each(["stale", "overcommitted"] as const)(
    "offers no one-tap accept for a %s decision",
    (kind) => {
      const accept = suggestionAccept(
        suggestion({
          kind,
          task_id: kind === "overcommitted" ? null : "task-2",
          task_title: kind === "overcommitted" ? null : "Reorganise the shed",
        }),
      );

      expect(accept).toBeNull();
    },
  );

  it("never accepts a suggestion that names no card", () => {
    expect(
      suggestionAccept(suggestion({ kind: "quick_win", task_id: null })),
    ).toBeNull();
  });
});
