import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskFilterBar } from "../../components/TaskFilterBar";
import { UNSCHEDULED_PRESET, type TaskDatePreset } from "../../lib/taskFilters";
import type { DateRange } from "../../ui";

const EMPTY_RANGE: DateRange = { after: null, before: null };

const DUE_PRESETS: TaskDatePreset[] = [
  { id: "overdue", label: "Overdue", after: null, before: "2026-09-26" },
  {
    id: "this-week",
    label: "This week",
    after: "2026-09-21",
    before: "2026-09-28",
  },
];

const SCHEDULED_PRESETS: TaskDatePreset[] = [
  {
    id: "today",
    label: "Today",
    after: "2026-09-26",
    before: "2026-09-27",
  },
  {
    id: "unscheduled",
    label: "Unscheduled",
    after: UNSCHEDULED_PRESET,
    before: null,
  },
];

function renderBar(overrides: Record<string, unknown> = {}) {
  const props = {
    priority: null,
    onPriorityChange: vi.fn(),
    due: EMPTY_RANGE,
    onDueChange: vi.fn(),
    duePresets: DUE_PRESETS,
    scheduled: EMPTY_RANGE,
    onScheduledChange: vi.fn(),
    scheduledPresets: SCHEDULED_PRESETS,
    shown: 0,
    total: null,
    onClearAll: vi.fn(),
    ...overrides,
  };
  render(<TaskFilterBar {...(props as Parameters<typeof TaskFilterBar>[0])} />);
  return props;
}

describe("TaskFilterBar two-row controls", () => {
  it("renders the filter triggers with no search bar and no Select all", () => {
    renderBar();

    expect(screen.queryByLabelText("Search tasks")).toBeNull();
    expect(screen.queryByRole("button", { name: /Select all/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Priority" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Due" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Scheduled" })).toBeVisible();
    expect(screen.getByText("Showing 0")).toBeVisible();
    expect(screen.getByRole("button", { name: "Clear all" })).toBeVisible();
  });

  it("renders the goal and life-area controls passed in beside priority", () => {
    renderBar({ children: <button type="button">Work</button> });

    expect(screen.getByRole("button", { name: "Work" })).toBeVisible();
  });

  it("reports a chosen priority from the menu", () => {
    const props = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Priority" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "P3" }));

    expect(props.onPriorityChange).toHaveBeenCalledWith(3);
  });

  it("reports a chosen due window from the range presets", () => {
    const props = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Due" }));
    fireEvent.click(screen.getByRole("button", { name: "This week" }));

    expect(props.onDueChange).toHaveBeenCalledWith({
      after: "2026-09-21",
      before: "2026-09-28",
    });
  });

  it("reports a chosen scheduled window from the range presets", () => {
    const props = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Scheduled" }));
    fireEvent.click(screen.getByRole("button", { name: "Today" }));

    expect(props.onScheduledChange).toHaveBeenCalledWith({
      after: "2026-09-26",
      before: "2026-09-27",
    });
  });

  it("reports the Unscheduled opt-out under Scheduled", () => {
    const props = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Scheduled" }));
    fireEvent.click(screen.getByRole("button", { name: "Unscheduled" }));

    expect(props.onScheduledChange).toHaveBeenCalledWith({
      after: UNSCHEDULED_PRESET,
      before: null,
    });
  });

  it("renders the count and clears an active filter chip", () => {
    const onRemove = vi.fn();
    renderBar({
      priority: 2,
      shown: 3,
      total: 10,
      activeFilters: [{ key: "priority", label: "Priority: P2", onRemove }],
    });

    expect(screen.getByText("Showing 3 of 10")).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: "Remove Priority: P2" }),
    );
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("falls back to the shown count when total is unknown", () => {
    renderBar({ shown: 4 });

    expect(screen.getByText("Showing 4")).toBeVisible();
  });

  it("clears every filter from Clear all", () => {
    const onClearAll = vi.fn();
    renderBar({ onClearAll });

    fireEvent.click(screen.getByRole("button", { name: "Clear all" }));

    expect(onClearAll).toHaveBeenCalledTimes(1);
  });
});
