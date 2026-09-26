import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BulkActionBar } from "../../components/BulkActionBar";
import { addDays, todayLocalIso } from "../../lib/dates";

function renderBar(
  overrides: Partial<Parameters<typeof BulkActionBar>[0]> = {},
) {
  const onActOnAll = vi.fn();
  const onAction = vi.fn();
  const onClear = vi.fn();
  render(
    <BulkActionBar
      selectedCount={2}
      matchCount={16}
      onActOnAll={onActOnAll}
      onAction={onAction}
      onClear={onClear}
      {...overrides}
    />,
  );
  return { onActOnAll, onAction, onClear };
}

describe("BulkActionBar scope lead", () => {
  it("shows the scope switch only while tasks are ticked", () => {
    renderBar({ selectedCount: 2, matchCount: 16 });

    expect(
      screen.getByRole("button", { name: "Act on all 16 matching" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("All 16 matching")).not.toBeInTheDocument();
  });

  it("switches scope by clearing the selection without invoking a verb", () => {
    const { onActOnAll, onAction } = renderBar({
      selectedCount: 2,
      matchCount: 16,
    });

    fireEvent.click(
      screen.getByRole("button", { name: "Act on all 16 matching" }),
    );

    expect(onActOnAll).toHaveBeenCalledTimes(1);
    expect(onAction).not.toHaveBeenCalled();
  });

  it("shows All N matching, with no scope button, when nothing is ticked", () => {
    renderBar({ selectedCount: 0, matchCount: 16 });

    expect(screen.queryByRole("button", { name: /act on all/i })).toBeNull();
    expect(screen.getByText("All 16 matching")).toBeInTheDocument();
    expect(screen.queryByText("0 selected")).not.toBeInTheDocument();
  });

  it("disables the lead when matchCount is unknown", () => {
    renderBar({ matchCount: null });

    expect(screen.getByRole("button", { name: /act on all/i })).toBeDisabled();
  });

  it("disables the lead when no tasks match", () => {
    renderBar({ matchCount: 0 });

    expect(screen.getByRole("button", { name: /act on all/i })).toBeDisabled();
  });

  it("shows the live selected count", () => {
    renderBar({ selectedCount: 3 });

    expect(screen.getByText("3 selected")).toBeInTheDocument();
  });
});

describe("BulkActionBar verbs", () => {
  it("emits complete with no value", () => {
    const { onAction } = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Complete" }));

    expect(onAction).toHaveBeenCalledWith("complete");
  });

  it("emits the chosen priority number", () => {
    const { onAction } = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Priority" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "P2" }));

    expect(onAction).toHaveBeenCalledWith("priority", 2);
  });

  it("emits the chosen life area", () => {
    const { onAction } = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Life area" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Work" }));

    expect(onAction).toHaveBeenCalledWith("life_area", "work");
  });

  it("emits the chosen reschedule date", () => {
    const { onAction } = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Reschedule" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Tomorrow" }));

    expect(onAction).toHaveBeenCalledWith(
      "reschedule",
      addDays(todayLocalIso(), 1),
    );
  });

  it("emits defer Backlog with null, distinct from any reschedule date", () => {
    const { onAction } = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Defer" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Backlog" }));

    expect(onAction).toHaveBeenCalledWith("defer", null);

    fireEvent.click(screen.getByRole("button", { name: "Reschedule" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Today" }));

    const reschedule = onAction.mock.calls.find(
      ([verb]) => verb === "reschedule",
    );
    expect(typeof reschedule?.[1]).toBe("string");
  });

  it("offers Backlog under Defer but not under Reschedule", () => {
    renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Reschedule" }));
    expect(
      screen.queryByRole("menuitem", { name: "Backlog" }),
    ).not.toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });

    fireEvent.click(screen.getByRole("button", { name: "Defer" }));
    expect(
      screen.getByRole("menuitem", { name: "Backlog" }),
    ).toBeInTheDocument();
  });

  it("emits delete from the destructive verb", () => {
    const { onAction } = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));

    expect(onAction).toHaveBeenCalledWith("delete");
  });

  it("clears the selection from the clear control", () => {
    const { onClear } = renderBar();

    fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));

    expect(onClear).toHaveBeenCalledTimes(1);
  });
});
