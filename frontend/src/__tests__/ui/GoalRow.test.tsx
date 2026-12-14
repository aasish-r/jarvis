import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GoalRow } from "../../ui";

describe("GoalRow", () => {
  it("opens the goal from the name button and marks it current", () => {
    const onOpen = vi.fn();
    render(
      <GoalRow name="Run a marathon" onOpen={onOpen} selected testId="r" />,
    );
    const open = screen.getByRole("button", { name: "Run a marathon" });
    expect(screen.getByTestId("r")).toHaveAttribute("aria-current", "true");
    fireEvent.click(open);
    expect(onOpen).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId("r"));
    expect(onOpen).toHaveBeenCalledTimes(2);
  });

  it("is plain text without onOpen", () => {
    render(<GoalRow name="Read more" testId="r" />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByTestId("r")).toHaveTextContent("Read more");
  });

  it("formats dates with the shared helper and shows status, area and summary", () => {
    render(
      <GoalRow
        name="G"
        status="on_hold"
        lifeArea="work"
        summary="5 / 42 km"
        startedAt="2026-03-04"
        deadline="2026-11-17"
      />,
    );
    expect(screen.getByText("on hold")).toBeInTheDocument();
    expect(screen.getByText("Work")).toBeInTheDocument();
    expect(screen.getByText("5 / 42 km")).toBeInTheDocument();
    expect(screen.getByText("Started: Mar 4")).toBeInTheDocument();
    expect(screen.getByText(/Target: Nov 17/)).toBeInTheDocument();
  });

  it("hides the active status when asked and shows the why prompt when empty", () => {
    render(
      <GoalRow
        name="G"
        status="active"
        hideActiveStatus
        why=""
        whyPrompt="Why?"
      />,
    );
    expect(screen.queryByText("active")).toBeNull();
    expect(screen.getByText("Why?")).toBeInTheDocument();
  });

  it("keeps actions and nested content independently clickable", () => {
    const onEdit = vi.fn();
    const onOpen = vi.fn();
    render(
      <GoalRow
        name="G"
        onOpen={onOpen}
        actions={<button onClick={onEdit}>Edit</button>}
      >
        <p>habits</p>
      </GoalRow>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(onEdit).toHaveBeenCalled();
    expect(onOpen).not.toHaveBeenCalled();
    expect(screen.getByText("habits")).toBeInTheDocument();
  });
});
