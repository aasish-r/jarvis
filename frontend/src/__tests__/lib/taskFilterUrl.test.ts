import { describe, expect, it, vi } from "vitest";
import {
  applyParsedToParams,
  buildChips,
  FILTER_PARAM_KEYS,
  hasInterpretation,
  parseTaskFilterParams,
  writeTaskFilterParams,
  type TaskFilterParamPatch,
} from "../../lib/taskFilterUrl";
import { UNSCHEDULED_PRESET } from "../../lib/taskFilters";
import type { ParsedTaskFilter, TaskFilter } from "../../types/tasks";

function params(query = ""): URLSearchParams {
  return new URLSearchParams(query);
}

function queryOf(searchParams: URLSearchParams): Record<string, string> {
  return Object.fromEntries(searchParams);
}

function chipHandlers() {
  return {
    clearPriority: vi.fn(),
    clearArea: vi.fn(),
    clearGoal: vi.fn(),
    clearDue: vi.fn(),
    clearScheduled: vi.fn(),
    clearCreatedBefore: vi.fn(),
    clearCreatedAfter: vi.fn(),
    clearSearch: vi.fn(),
  };
}

describe("parseTaskFilterParams", () => {
  const cases: [string, TaskFilter][] = [
    ["priority=1", { priority: 1 }],
    ["priority=5", { priority: 5 }],
    ["area=work", { life_area: "work" }],
    ["area=personal", { life_area: "personal" }],
    ["goal=goal-1", { goal_id: "goal-1" }],
    ["due_after=2026-09-01", { due_after: "2026-09-01" }],
    ["due_before=2026-10-01", { due_before: "2026-10-01" }],
    ["scheduled_after=2026-09-16", { scheduled_after: "2026-09-16" }],
    ["scheduled_before=2026-09-17", { scheduled_before: "2026-09-17" }],
    ["created_after=2026-09-01", { created_after: "2026-09-01" }],
    ["created_before=2026-10-01", { created_before: "2026-10-01" }],
    ["unscheduled=true", { unscheduled: true }],
    ["q=retro", { q: "retro" }],
  ];

  it.each(cases)("parses %s", (query, expected) => {
    expect(parseTaskFilterParams(params(query)).filter).toEqual(expected);
  });

  it("reads every filter key at once", () => {
    const parsed = parseTaskFilterParams(
      params(
        "priority=2&area=work&goal=goal-1" +
          "&due_after=2026-09-01&due_before=2026-10-01" +
          "&scheduled_after=2026-09-16&scheduled_before=2026-09-17" +
          "&created_after=2026-09-01&created_before=2026-10-01" +
          "&unscheduled=true&q=retro",
      ),
    );

    expect(parsed.filter).toEqual({
      priority: 2,
      life_area: "work",
      goal_id: "goal-1",
      due_after: "2026-09-01",
      due_before: "2026-10-01",
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
      created_after: "2026-09-01",
      created_before: "2026-10-01",
      unscheduled: true,
      q: "retro",
    });
  });

  const invalid: [string, TaskFilter][] = [
    ["priority=0", {}],
    ["priority=6", {}],
    ["priority=high", {}],
    ["priority=", {}],
    ["area=home", {}],
    ["unscheduled=yes", {}],
    ["unscheduled=false", {}],
    ["goal=", {}],
    ["due_after=", {}],
  ];

  it.each(invalid)("drops invalid %s", (query, expected) => {
    expect(parseTaskFilterParams(params(query)).filter).toEqual(expected);
  });

  it("reads the view, defaulting to week", () => {
    expect(parseTaskFilterParams(params()).view).toBe("week");
    expect(parseTaskFilterParams(params("view=board")).view).toBe("board");
    expect(parseTaskFilterParams(params("view=calendar")).view).toBe("week");
  });

  it("keeps the raw search text but trims the predicate", () => {
    const searchParams = params();
    searchParams.set("q", "  retro  ");

    const parsed = parseTaskFilterParams(searchParams);

    expect(parsed.search).toBe("  retro  ");
    expect(parsed.filter).toEqual({ q: "retro" });
  });

  it("omits a whitespace-only search", () => {
    const searchParams = params();
    searchParams.set("q", "   ");

    expect(parseTaskFilterParams(searchParams).filter).toEqual({});
  });
});

describe("writeTaskFilterParams", () => {
  const writes: [TaskFilterParamPatch, Record<string, string>][] = [
    [{ priority: 2 }, { priority: "2" }],
    [{ life_area: "personal" }, { area: "personal" }],
    [{ goal_id: "goal-1" }, { goal: "goal-1" }],
    [{ due_after: "2026-09-01" }, { due_after: "2026-09-01" }],
    [{ due_before: "2026-10-01" }, { due_before: "2026-10-01" }],
    [{ scheduled_after: "2026-09-16" }, { scheduled_after: "2026-09-16" }],
    [{ scheduled_before: "2026-09-17" }, { scheduled_before: "2026-09-17" }],
    [{ created_after: "2026-09-01" }, { created_after: "2026-09-01" }],
    [{ created_before: "2026-10-01" }, { created_before: "2026-10-01" }],
    [{ unscheduled: true }, { unscheduled: "true" }],
    [{ q: "retro" }, { q: "retro" }],
  ];

  it.each(writes)("writes %o", (patch, expected) => {
    const searchParams = params();
    writeTaskFilterParams(searchParams, patch);
    expect(queryOf(searchParams)).toEqual(expected);
  });

  it("deletes a param when its patch value is null", () => {
    const searchParams = params(
      "priority=2&area=work&goal=goal-1&due_after=2026-09-01" +
        "&due_before=2026-10-01&scheduled_after=2026-09-16" +
        "&scheduled_before=2026-09-17&created_after=2026-09-01" +
        "&created_before=2026-10-01&unscheduled=true&q=retro",
    );

    writeTaskFilterParams(searchParams, {
      priority: null,
      life_area: null,
      goal_id: null,
      due_after: null,
      due_before: null,
      scheduled_after: null,
      scheduled_before: null,
      created_after: null,
      created_before: null,
      unscheduled: null,
      q: null,
    });

    expect(queryOf(searchParams)).toEqual({});
  });

  it("leaves params outside the patch alone", () => {
    const searchParams = params("view=board&priority=1");
    writeTaskFilterParams(searchParams, { priority: 2 });
    expect(queryOf(searchParams)).toEqual({ view: "board", priority: "2" });
  });

  it("retires unscheduled when a scheduled window is written", () => {
    const searchParams = params(
      "unscheduled=true&scheduled_after=2026-09-01&scheduled_before=2026-09-02",
    );

    writeTaskFilterParams(searchParams, {
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
    });

    expect(queryOf(searchParams)).toEqual({
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
    });
  });

  it("clears the scheduled window when unscheduled is written", () => {
    const searchParams = params(
      "scheduled_after=2026-09-16&scheduled_before=2026-09-17",
    );

    writeTaskFilterParams(searchParams, { unscheduled: true });

    expect(queryOf(searchParams)).toEqual({ unscheduled: "true" });
  });

  it("clears every scheduled param together", () => {
    const searchParams = params(
      "scheduled_after=2026-09-16&scheduled_before=2026-09-17&unscheduled=true",
    );

    writeTaskFilterParams(searchParams, {
      scheduled_after: null,
      scheduled_before: null,
    });

    expect(queryOf(searchParams)).toEqual({});
  });

  it("writes the Unscheduled sentinel as the flag, not a window", () => {
    const searchParams = params(
      "scheduled_after=2026-09-16&scheduled_before=2026-09-17",
    );

    writeTaskFilterParams(searchParams, {
      scheduled_after: UNSCHEDULED_PRESET,
      scheduled_before: "2026-09-17",
    });

    expect(queryOf(searchParams)).toEqual({ unscheduled: "true" });
  });

  it("does not disturb the other date window", () => {
    const searchParams = params(
      "scheduled_after=2026-09-16&scheduled_before=2026-09-17",
    );

    writeTaskFilterParams(searchParams, {
      due_after: "2026-09-01",
      due_before: "2026-10-01",
    });

    expect(queryOf(searchParams)).toEqual({
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
      due_after: "2026-09-01",
      due_before: "2026-10-01",
    });
  });

  it("leaves the legacy preset params to Clear all and parsed sentences", () => {
    const searchParams = params("due=overdue&scheduled=today&priority=1");

    writeTaskFilterParams(searchParams, { priority: 2 });

    expect(queryOf(searchParams)).toEqual({
      due: "overdue",
      scheduled: "today",
      priority: "2",
    });
  });
});

describe("applyParsedToParams", () => {
  it("applies a parsed sentence's interpretation", () => {
    const searchParams = params(
      "view=board&priority=5&area=personal&due=overdue&scheduled=today&q=old",
    );

    applyParsedToParams(searchParams, {
      status: "open",
      priority: 1,
      life_area: "work",
      goal_id: "goal-1",
      due_after: "2026-09-01",
      due_before: "2026-10-01",
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
      created_after: "2026-09-01",
      created_before: "2026-10-01",
      query: "  party  ",
    });

    expect(queryOf(searchParams)).toEqual({
      view: "board",
      priority: "1",
      area: "work",
      goal: "goal-1",
      due_after: "2026-09-01",
      due_before: "2026-10-01",
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
      created_after: "2026-09-01",
      created_before: "2026-10-01",
      q: "party",
    });
  });

  it("prefers the unscheduled flag over the parsed windows", () => {
    const searchParams = params("view=week&priority=3");

    applyParsedToParams(searchParams, {
      unscheduled: true,
      due_after: "2026-09-01",
      due_before: "2026-10-01",
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
    });

    expect(queryOf(searchParams)).toEqual({
      view: "week",
      unscheduled: "true",
    });
  });

  it("sweeps every filter and legacy param on Clear all", () => {
    const filterParams = FILTER_PARAM_KEYS.map((key) => `${key}=value`).join(
      "&",
    );
    const searchParams = params(`${filterParams}&view=board`);

    applyParsedToParams(searchParams, {});

    expect(queryOf(searchParams)).toEqual({ view: "board" });
  });

  it("sweeps the legacy preset keys when applying a sentence", () => {
    const searchParams = params(
      "due=overdue&scheduled=today&due_after=2026-09-01&q=old",
    );

    applyParsedToParams(searchParams, { priority: 2 });

    expect(queryOf(searchParams)).toEqual({ priority: "2" });
  });
});

describe("hasInterpretation", () => {
  const narrowing: [string, ParsedTaskFilter][] = [
    ["priority", { priority: 1 }],
    ["life_area", { life_area: "work" }],
    ["goal_id", { goal_id: "goal-1" }],
    ["due_after", { due_after: "2026-09-01" }],
    ["due_before", { due_before: "2026-10-01" }],
    ["scheduled_after", { scheduled_after: "2026-09-16" }],
    ["scheduled_before", { scheduled_before: "2026-09-17" }],
    ["created_after", { created_after: "2026-09-01" }],
    ["created_before", { created_before: "2026-10-01" }],
    ["unscheduled", { unscheduled: true }],
    ["query", { query: "party" }],
  ];

  it.each(narrowing)("recognises %s as narrowing", (_label, parsed) => {
    expect(hasInterpretation(parsed)).toBe(true);
  });

  const empty: [string, ParsedTaskFilter][] = [
    ["an empty parse", {}],
    ["a status-only parse", { status: "open" }],
    ["a blank query", { query: "   " }],
    ["a null priority", { priority: null }],
  ];

  it.each(empty)("ignores %s", (_label, parsed) => {
    expect(hasInterpretation(parsed)).toBe(false);
  });
});

describe("buildChips", () => {
  it("builds every active chip in the bar's order", () => {
    const handlers = chipHandlers();

    const chips = buildChips(
      {
        priority: 2,
        life_area: "work",
        goal_id: "goal-1",
        due_after: "2026-09-21",
        due_before: "2026-09-28",
        scheduled_after: "2026-09-16",
        scheduled_before: "2026-09-17",
        created_before: "2026-10-01",
        created_after: "2026-09-01",
        q: "party",
      },
      { ...handlers, goalName: "Ship it", searchText: "party" },
    );

    expect(chips.map((chip) => chip.key)).toEqual([
      "priority",
      "area",
      "goal",
      "due",
      "scheduled",
      "created_before",
      "created_after",
      "q",
    ]);
    expect(chips.map((chip) => chip.label)).toEqual([
      "Priority: P2",
      "Life area: Work",
      "Goal: Ship it",
      "Due Sep 21 – Sep 27",
      "Scheduled Sep 16",
      "Created before Oct 1",
      "Created: Sep 1",
      "Search: “party”",
    ]);
  });

  it("routes each chip to its own remover", () => {
    const handlers = chipHandlers();
    const chips = buildChips(
      {
        priority: 2,
        life_area: "work",
        goal_id: "goal-1",
        due_after: "2026-09-21",
        due_before: "2026-09-28",
        scheduled_after: "2026-09-16",
        scheduled_before: "2026-09-17",
        created_before: "2026-10-01",
        created_after: "2026-09-01",
        q: "party",
      },
      { ...handlers, goalName: "Ship it", searchText: "party" },
    );

    for (const chip of chips) chip.onRemove();

    expect(handlers.clearPriority).toHaveBeenCalledTimes(1);
    expect(handlers.clearArea).toHaveBeenCalledTimes(1);
    expect(handlers.clearGoal).toHaveBeenCalledTimes(1);
    expect(handlers.clearDue).toHaveBeenCalledTimes(1);
    expect(handlers.clearScheduled).toHaveBeenCalledTimes(1);
    expect(handlers.clearCreatedBefore).toHaveBeenCalledTimes(1);
    expect(handlers.clearCreatedAfter).toHaveBeenCalledTimes(1);
    expect(handlers.clearSearch).toHaveBeenCalledTimes(1);
  });

  it("labels a goal without a known name simply as Goal", () => {
    const chips = buildChips(
      { goal_id: "goal-1" },
      { ...chipHandlers(), goalName: null },
    );

    expect(chips.map((chip) => chip.label)).toEqual(["Goal"]);
  });

  it("shares one remover between unscheduled and a scheduled window", () => {
    const handlers = chipHandlers();
    const chips = buildChips(
      { unscheduled: true, scheduled_after: "2026-09-16" },
      { ...handlers, searchText: "" },
    );

    expect(chips.map((chip) => chip.label)).toEqual([
      "Unscheduled",
      "Scheduled from Sep 16",
    ]);
    for (const chip of chips) chip.onRemove();
    expect(handlers.clearScheduled).toHaveBeenCalledTimes(2);
  });

  it("tracks raw typing instead of the debounced query", () => {
    const chips = buildChips(
      { q: "ret" },
      { ...chipHandlers(), searchText: "retro" },
    );

    expect(chips.map((chip) => chip.label)).toEqual(["Search: “retro”"]);
  });

  it("falls back to the predicate's query when no raw text is given", () => {
    const chips = buildChips({ q: "retro" }, chipHandlers());

    expect(chips.map((chip) => chip.label)).toEqual(["Search: “retro”"]);
  });

  it("builds no chips for an empty filter or a blank search", () => {
    expect(buildChips({}, chipHandlers())).toEqual([]);
    expect(buildChips({}, { ...chipHandlers(), searchText: "   " })).toEqual(
      [],
    );
  });
});
