import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskFilterBar } from "../../components/TaskFilterBar";

function renderBar(overrides: Record<string, unknown> = {}) {
  const props = {
    priority: null,
    onPriorityChange: vi.fn(),
    due: null,
    onDueChange: vi.fn(),
    scheduled: null,
    onScheduledChange: vi.fn(),
    search: "",
    onSearchChange: vi.fn(),
    shown: 0,
    total: null,
    ...overrides,
  };
  render(<TaskFilterBar {...(props as Parameters<typeof TaskFilterBar>[0])} />);
  return props;
}

describe("TaskFilterBar", () => {
  it("reports a chosen priority from the menu", () => {
    const props = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Priority" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "P3" }));

    expect(props.onPriorityChange).toHaveBeenCalledWith(3);
  });

  it("reports a chosen due preset from the menu", () => {
    const props = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Due" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Due: Overdue" }));

    expect(props.onDueChange).toHaveBeenCalledWith("overdue");
  });

  it("reports a chosen scheduled preset from the menu", () => {
    const props = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Scheduled" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Scheduled: Today" }));

    expect(props.onScheduledChange).toHaveBeenCalledWith("today");
  });

  it("reports a typed search term", () => {
    const props = renderBar();

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "retro" },
    });

    expect(props.onSearchChange).toHaveBeenCalledWith("retro");
  });

  it("asks Jarvis with the search text from the button", () => {
    const onSearchSubmit = vi.fn();
    renderBar({ search: "retro soon", onSearchSubmit });

    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));

    expect(onSearchSubmit).toHaveBeenCalledWith("retro soon");
  });

  it("asks Jarvis with the search text on Enter", () => {
    const onSearchSubmit = vi.fn();
    renderBar({ search: "retro soon", onSearchSubmit });

    fireEvent.submit(
      screen.getByLabelText<HTMLInputElement>("Search tasks").form!,
    );

    expect(onSearchSubmit).toHaveBeenCalledWith("retro soon");
  });

  it("shows the understanding state while parsing", () => {
    renderBar({ parsing: true });

    expect(screen.getByText("Understanding…")).toBeVisible();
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
});
