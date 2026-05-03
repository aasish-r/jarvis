import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TasksViewTabs } from "../components/TasksViewTabs";

describe("TasksViewTabs", () => {
  it("renders both tab labels", () => {
    render(<TasksViewTabs value="week" onChange={vi.fn()} />);
    expect(screen.getByRole("tab", { name: /week view/i })).toBeInTheDocument();
    expect(
      screen.getByRole("tab", { name: /board view/i }),
    ).toBeInTheDocument();
  });

  it("marks the active tab with aria-selected", () => {
    render(<TasksViewTabs value="board" onChange={vi.fn()} />);
    expect(screen.getByRole("tab", { name: /board view/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("tab", { name: /week view/i })).toHaveAttribute(
      "aria-selected",
      "false",
    );
  });

  it("calls onChange with the clicked tab value", () => {
    const onChange = vi.fn();
    render(<TasksViewTabs value="week" onChange={onChange} />);
    fireEvent.click(screen.getByRole("tab", { name: /board view/i }));
    expect(onChange).toHaveBeenCalledWith("board");
  });
});
