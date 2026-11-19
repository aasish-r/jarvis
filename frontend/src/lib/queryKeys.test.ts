import { describe, expect, it } from "vitest";
import { EFFECT_RESOURCES } from "./effects";
import { queryKeys } from "./queryKeys";

/**
 * Resources whose query-key factory is named differently from the wire token:
 * the backend's singular `memory` resource is read through the plural
 * `queryKeys.memories()` factory.
 */
const FACTORY_NAMES: Record<string, string> = {
  memory: "memories",
};

describe("queryKeys", () => {
  it("has a factory for every resource in EFFECT_RESOURCES", () => {
    for (const resource of Object.keys(EFFECT_RESOURCES)) {
      expect(queryKeys).toHaveProperty(FACTORY_NAMES[resource] ?? resource);
    }
  });

  it("returns a namespace key when the identity is omitted", () => {
    expect(queryKeys.dayPlan()).toEqual(["dayPlan"]);
    expect(queryKeys.momentum()).toEqual(["momentum"]);
    expect(queryKeys.tasks.weekTasks()).toEqual(["weekTasks"]);
    expect(queryKeys.tasks.insights()).toEqual(["insights"]);
    expect(queryKeys.journal.reflections()).toEqual(["journal-reflections"]);
    expect(queryKeys.journal.entryDates()).toEqual(["entryDates"]);
    expect(queryKeys.learnings.detail()).toEqual(["learning"]);
  });

  it("builds identity-scoped keys", () => {
    expect(queryKeys.dayPlan("2026-09-16")).toEqual(["dayPlan", "2026-09-16"]);
    expect(queryKeys.momentum("2026-09-16")).toEqual([
      "momentum",
      "2026-09-16",
    ]);
    expect(queryKeys.tasks.weekTasks("2026-09-14")).toEqual([
      "weekTasks",
      "2026-09-14",
    ]);
    expect(queryKeys.tasks.insights("2026-09-14")).toEqual([
      "insights",
      "2026-09-14",
    ]);
    expect(queryKeys.journal.reflections("2026-09-16")).toEqual([
      "journal-reflections",
      "2026-09-16",
    ]);
    expect(queryKeys.journal.entryDates("2026-09-01", "2026-09-30")).toEqual([
      "entryDates",
      "2026-09-01",
      "2026-09-30",
    ]);
    expect(queryKeys.learnings.detail("abc")).toEqual(["learning", "abc"]);
  });

  it("keeps the finance trends key under the finance family", () => {
    expect(queryKeys.finance.trends({ months: 6 }).slice(0, 2)).toEqual([
      "finance",
      "trends",
    ]);
    expect(queryKeys.finance.trends()).toEqual(["finance", "trends"]);
  });

  it("exposes the task keys the tasks effect owns", () => {
    expect(queryKeys.tasks.backlog()).toEqual(["backlog"]);
    expect(queryKeys.tasks.openTasks()).toEqual(["openTasks"]);
    expect(queryKeys.tasks.board()).toEqual(["board"]);
  });

  it("keeps note list filters in the key", () => {
    expect(queryKeys.notes.list()).toEqual(["notes"]);
    expect(queryKeys.notes.list({ favourites_only: false })).toEqual([
      "notes",
      { favourites_only: false },
    ]);
    expect(queryKeys.notes.lists()).toEqual(["noteLists"]);
    expect(queryKeys.notes.tags()).toEqual(["noteTags"]);
  });

  it("scopes the transformation calendar by goal and month", () => {
    expect(queryKeys.progress.transformationCalendar()).toEqual([
      "progress",
      "transformation-calendar",
    ]);
    expect(queryKeys.progress.transformationCalendar("g1")).toEqual([
      "progress",
      "transformation-calendar",
      "g1",
    ]);
    expect(queryKeys.progress.transformationCalendar("g1", "2026-09")).toEqual([
      "progress",
      "transformation-calendar",
      "g1",
      "2026-09",
    ]);
    // The disabled initial state keeps its own key: null is an identity, only
    // an omitted argument is the namespace.
    expect(queryKeys.progress.transformationCalendar(null, "2026-09")).toEqual([
      "progress",
      "transformation-calendar",
      null,
      "2026-09",
    ]);
  });

  it("covers the ProgressCalendar per-date families", () => {
    // Learning evidence for a day (the `learnings` resource owns the family).
    expect(queryKeys.learnings.evidenceByDate()).toEqual(["learnings"]);
    expect(queryKeys.learnings.evidenceByDate("2026-09-16")).toEqual([
      "learnings",
      "2026-09-16",
    ]);
    expect(queryKeys.learnings.evidenceByDate(null)).toEqual([
      "learnings",
      null,
    ]);

    // Completed tasks for a day (the `tasks` resource owns the family).
    expect(queryKeys.tasks.completedByDate()).toEqual(["tasks"]);
    expect(queryKeys.tasks.completedByDate("2026-09-16")).toEqual([
      "tasks",
      "2026-09-16",
    ]);
    expect(queryKeys.tasks.completedByDate(null)).toEqual(["tasks", null]);

    // Goal-progress notes for a day (the `progress` resource owns the family).
    expect(queryKeys.goalProgress()).toEqual(["goal-progress"]);
    expect(queryKeys.goalProgress("2026-09-16", ["g1", "g2"])).toEqual([
      "goal-progress",
      "2026-09-16",
      ["g1", "g2"],
    ]);
    expect(queryKeys.goalProgress(null, [])).toEqual([
      "goal-progress",
      null,
      [],
    ]);

    // One goal's notes sit under the same prefix, so the Effects refresh them.
    expect(queryKeys.goalProgressForGoal("g1")).toEqual([
      "goal-progress",
      "goal",
      "g1",
    ]);
  });

  it("covers the foods search keys", () => {
    expect(queryKeys.foods.search("oats", 10)).toEqual([
      "foods",
      "search",
      "oats",
      10,
    ]);
  });

  it("covers the fitness sub-keys", () => {
    expect(queryKeys.fitness.all()).toEqual(["fitness"]);
    expect(queryKeys.fitness.weight("4w")).toEqual(["fitness", "weight", "4w"]);
    expect(queryKeys.fitness.deficit("4w")).toEqual([
      "fitness",
      "deficit",
      "4w",
    ]);
    expect(queryKeys.fitness.meals("2026-09-16")).toEqual([
      "fitness",
      "meals",
      "2026-09-16",
    ]);
    expect(queryKeys.fitness.days("2026-09-01", "2026-09-30")).toEqual([
      "fitness",
      "days",
      "2026-09-01",
      "2026-09-30",
    ]);
    expect(queryKeys.fitness.kcal("4w")).toEqual(["fitness", "kcal", "4w"]);
    expect(queryKeys.fitness.milestones(5)).toEqual([
      "fitness",
      "milestones",
      5,
    ]);
    expect(queryKeys.fitness.dashboard("2026-09-16")).toEqual([
      "fitness",
      "dashboard",
      "2026-09-16",
    ]);
    expect(queryKeys.fitness.heatmap(12)).toEqual(["fitness", "heatmap", 12]);
  });

  it("covers the suggestion keys", () => {
    expect(queryKeys.suggestions.list()).toEqual(["suggestions"]);
    expect(queryKeys.suggestions.count()).toEqual(["suggestionsCount"]);
    expect(queryKeys.suggestions.planning()).toEqual(["planningSuggestions"]);
    expect(queryKeys.suggestions.planning("2026-09-16")).toEqual([
      "planningSuggestions",
      "2026-09-16",
    ]);
    // A null journal date is the disabled initial state, not the namespace.
    expect(queryKeys.suggestions.planning(null)).toEqual([
      "planningSuggestions",
      null,
    ]);
  });

  it("covers the journal history keys", () => {
    expect(queryKeys.journal.weeklySummaries()).toEqual([
      "weekly-summary",
      "history",
    ]);
    expect(queryKeys.journal.monthlyReflections()).toEqual([
      "monthly-reflections",
      "history",
    ]);
  });

  it("covers the health keys", () => {
    expect(queryKeys.health.all()).toEqual(["health"]);
    expect(queryKeys.health.connect()).toEqual(["health-connect"]);
    expect(queryKeys.health.timeline("u1", { status: "open" })).toEqual([
      "health",
      "timeline",
      "u1",
      { status: "open" },
    ]);
    expect(queryKeys.health.issues("diet", { category: "a" }, "u1")).toEqual([
      "health",
      "issues",
      "diet",
      { category: "a" },
      "u1",
    ]);
    expect(
      queryKeys.health.cycleRail("u1", "2026-09-01", "2026-09-30"),
    ).toEqual(["health-connect", "rail", "u1", "2026-09-01", "2026-09-30"]);
  });

  it("covers wellbeing, notifications, and gcal namespaces", () => {
    expect(queryKeys.wellbeing.all()).toEqual(["wellbeing"]);
    expect(queryKeys.wellbeing.devices()).toEqual(["wellbeing", "devices"]);
    expect(queryKeys.wellbeing.domains()).toEqual(["wellbeing", "domains"]);
    expect(queryKeys.notifications.inbox()).toEqual(["notificationInbox"]);
    expect(queryKeys.notifications.channels()).toEqual([
      "notifications",
      "channels",
    ]);
    expect(queryKeys.gcal.all()).toEqual(["gcal"]);
    expect(queryKeys.gcal.calendars()).toEqual(["gcal", "calendars"]);
    expect(queryKeys.gcal.connection()).toEqual(["gcal", "connection"]);
  });

  it("covers single-key resources and mental", () => {
    expect(queryKeys.goals()).toEqual(["goals"]);
    expect(queryKeys.conversation()).toEqual(["conversation"]);
    expect(queryKeys.settings()).toEqual(["settings"]);
    expect(queryKeys.profiles()).toEqual(["profiles"]);
    expect(queryKeys.guidelines()).toEqual(["guidelines", "active"]);
    expect(queryKeys.memories()).toEqual(["memories"]);
    expect(queryKeys.limitations()).toEqual(["limitations", "open"]);
    expect(queryKeys.learnings.list()).toEqual(["learnings"]);
    expect(queryKeys.learnings.active()).toEqual(["learnings", "active"]);
    expect(queryKeys.mental.all()).toEqual(["mental"]);
    expect(queryKeys.mental.focusDashboard("2026-09-16")).toEqual([
      "mental",
      "focus-dashboard",
      "2026-09-16",
    ]);
    expect(queryKeys.mental.focusOverview("2026-09-16")).toEqual([
      "mental",
      "focus-overview",
      "2026-09-16",
      2,
    ]);
    expect(queryKeys.mental.focusOverview("2026-09-16", 4)).toEqual([
      "mental",
      "focus-overview",
      "2026-09-16",
      4,
    ]);
  });
});
