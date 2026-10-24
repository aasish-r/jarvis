import { describe, expect, it } from "vitest";
import type { BoardSuggestion } from "../api/coaching";
import { suggestionAccept } from "./boardSuggestion";

function suggestion(overrides: Partial<BoardSuggestion> = {}): BoardSuggestion {
  return {
    id: "sug-1",
    title: "Keep 'Review the diff' on today",
    reason: "carried 3 days",
    kind: "carried",
    section: "today",
    task_title: "Review the diff",
    task_id: "task-1",
    ...overrides,
  };
}

describe("suggestionAccept", () => {
  it("keeps a carried card on today", () => {
    const accept = suggestionAccept(suggestion({ kind: "carried" }));

    expect(accept).not.toBeNull();
    expect(accept?.params).toEqual({ zone: "today" });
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

    expect(accept?.params).toEqual({ zone: "today" });
    expect(accept?.label).toBe("Add to today");
    expect(accept?.done("Buy stamps")).toBe('Added "Buy stamps" to today.');
  });

  it("puts a card whose deadline is today or past on today", () => {
    const accept = suggestionAccept(
      suggestion({
        kind: "due_today",
        title: "'Post the form' is due — put it on today?",
        task_title: "Post the form",
      }),
    );

    expect(accept?.params).toEqual({ zone: "today" });
    expect(accept?.label).toBe("Add to today");
  });

  it("schedules a this-week card on its own due date", () => {
    const accept = suggestionAccept(
      suggestion({
        kind: "due_this_week",
        section: "this_week",
        title: "'Write the talk' is due Thursday — give it a day",
        task_title: "Write the talk",
        on_date: "2026-10-27",
      }),
    );

    expect(accept?.params).toEqual({
      zone: "this_week",
      on_date: "2026-10-27",
    });
    expect(accept?.label).toBe("Add to this week");
    expect(accept?.done("Write the talk")).toBe(
      'Added "Write the talk" to this week.',
    );
  });

  it("offers no accept for a week card without its target date", () => {
    const accept = suggestionAccept(
      suggestion({
        kind: "due_this_week",
        section: "this_week",
        on_date: null,
        task_title: "Write the talk",
      }),
    );

    // Failing closed beats silently scheduling the card for tomorrow.
    expect(accept).toBeNull();
  });

  it("offers no one-tap accept for a stale decision", () => {
    const accept = suggestionAccept(
      suggestion({
        kind: "stale",
        section: "worth_a_look",
        task_id: "task-2",
        task_title: "Reorganise the shed",
      }),
    );

    expect(accept).toBeNull();
  });
});
