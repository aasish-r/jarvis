import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BulkActionBar } from "../../components/BulkActionBar";
import { addDays, todayLocalIso } from "../../lib/dates";

function renderBar(
  overrides: Partial<Parameters<typeof BulkActionBar>[0]> = {},
) {
  const onAction = vi.fn();
  const onClear = vi.fn();
  render(
    <BulkActionBar
      selectedCount={2}
      onAction={onAction}
      onClear={onClear}
      {...overrides}
    />,
  );
  return { onAction, onClear };
}

describe("BulkActionBar selection lead", () => {
  it("shows the live selected count", () => {
    renderBar({ selectedCount: 3 });

    expect(screen.getByText("3 selected")).toBeInTheDocument();
  });

  it("offers no act-on-all scope control", () => {
    renderBar({ selectedCount: 2 });

    expect(screen.queryByRole("button", { name: /act on all/i })).toBeNull();
    expect(screen.queryByText(/matching/i)).toBeNull();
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
