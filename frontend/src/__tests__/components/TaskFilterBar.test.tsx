import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskFilterBar } from "../../components/TaskFilterBar";

describe("TaskFilterBar", () => {
  it("reports a chosen priority from the menu", () => {
    const onPriorityChange = vi.fn();
    render(
      <TaskFilterBar
        priority={null}
        onPriorityChange={onPriorityChange}
        shown={0}
        total={null}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Priority" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "P3" }));

    expect(onPriorityChange).toHaveBeenCalledWith(3);
  });

  it("renders the count and clears an active filter chip", () => {
    const onRemove = vi.fn();
    render(
      <TaskFilterBar
        priority={2}
        onPriorityChange={vi.fn()}
        shown={3}
        total={10}
        activeFilters={[
          { key: "priority", label: "Priority: P2", onRemove },
        ]}
      />,
    );

    expect(screen.getByText("Showing 3 of 10")).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: "Remove Priority: P2" }),
    );
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("falls back to the shown count when total is unknown", () => {
    render(
      <TaskFilterBar
        priority={null}
        onPriorityChange={vi.fn()}
        shown={4}
        total={null}
      />,
    );

    expect(screen.getByText("Showing 4")).toBeVisible();
  });
});
