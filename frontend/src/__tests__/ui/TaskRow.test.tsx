import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskRow } from "../../ui";

describe("TaskRow", () => {
  it("renders a list item with a complete circle by default", () => {
    const onToggle = vi.fn();
    render(
      <ul>
        <TaskRow title="Pay rent" onToggle={onToggle} />
      </ul>,
    );
    expect(screen.getByRole("listitem")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Complete Pay rent" }));
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("composes the compact density with slots and root props", () => {
    const onRootClick = vi.fn();
    const onToggle = vi.fn();
    render(
      <TaskRow
        as="div"
        density="compact"
        title="Card task"
        eyebrow="#7"
        dragHandle={<button aria-label="Drag #7">grip</button>}
        actions={<button>Act</button>}
        footer={<p>Footer</p>}
        toggleLabel="Complete Card task"
        onToggle={onToggle}
        rootProps={{ onClick: onRootClick, role: "button", tabIndex: 0 }}
      />,
    );
    expect(screen.getByText("#7")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Drag #7" })).toBeInTheDocument();
    expect(screen.getByText("Footer")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Complete Card task" }));
    // The circle must not bubble into the card's own click (open detail).
    expect(onToggle).toHaveBeenCalledTimes(1);
    expect(onRootClick).not.toHaveBeenCalled();
  });

  it("can hide the circle, keep a spacer, or draw a plain strike", () => {
    const { rerender } = render(<TaskRow as="div" title="A" hideToggle />);
    expect(screen.queryByRole("button")).toBeNull();
    rerender(<TaskRow as="div" title="A" toggleSpacer />);
    expect(screen.queryByRole("button")).toBeNull();
    rerender(<TaskRow as="div" title="A" state="done" strike="line" />);
    expect(screen.getByText("A").className).toContain("line-through");
    expect(screen.queryByTestId("task-strike")).toBeNull();
  });

  it("makes the title a button when onTitleClick is given", () => {
    const open = vi.fn();
    render(<TaskRow as="div" title="Open me" onTitleClick={open} />);
    fireEvent.click(screen.getByRole("button", { name: "Open me" }));
    expect(open).toHaveBeenCalled();
  });
});
