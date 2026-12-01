import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { registerViewComponent } from "../../viewComponents/registry";
import { PanelSet } from "../../components/PanelSet";

describe("PanelSet", () => {
  it("renders each view as a section, in order", () => {
    render(
      <PanelSet
        views={[
          { component_id: "a.one", title: "First", params: {} },
          { component_id: "b.two", title: "Second", params: {} },
        ]}
      />,
    );

    const panels = screen.getAllByTestId("view-panel");
    expect(panels).toHaveLength(2);
    expect(panels[0]).toHaveAttribute("data-component-id", "a.one");
    expect(panels[1]).toHaveAttribute("data-component-id", "b.two");
    expect(screen.getByText("First")).toBeInTheDocument();
    expect(screen.getByText("Second")).toBeInTheDocument();
  });

  it("renders nothing when the set is empty", () => {
    render(<PanelSet views={[]} />);

    expect(screen.queryByTestId("view-panel")).not.toBeInTheDocument();
  });
});

describe("PanelSet layout", () => {
  // jsdom has no layout engine, so these pin the flex contract that keeps a
  // tall set scrolling instead of squeezing sections into each other (the day
  // calendar's hour grid once painted across the Goal list stacked below it).
  it("stacks sections at their content height inside one scroll region", () => {
    render(
      <PanelSet
        views={[
          { component_id: "a.calendar", title: "Your day", params: {} },
          { component_id: "b.goals", title: "Goal list", params: {} },
        ]}
      />,
    );

    expect(screen.getByTestId("panel-set")).toHaveClass("overflow-y-auto");
    for (const panel of screen.getAllByTestId("view-panel")) {
      expect(panel).toHaveClass("shrink-0");
      expect(panel).not.toHaveClass("min-h-0");
    }
  });

  it("keeps a fill view most of the Pane when other views stack below it", () => {
    registerViewComponent({
      id: "test.fill",
      title: "Board",
      form: "pane",
      fill: true,
      component: () => <div>board</div>,
    });
    render(
      <PanelSet
        views={[
          { component_id: "test.fill", title: "Board", params: {} },
          { component_id: "b.goals", title: "Goal list", params: {} },
        ]}
      />,
    );

    const [fill, stacked] = screen.getAllByTestId("view-panel");
    expect(fill).toHaveAttribute("data-fill", "true");
    expect(fill).toHaveClass("flex-1");
    expect(stacked).toHaveClass("shrink-0");
    const below = screen.getByTestId("panel-set-below-fill");
    expect(below).toHaveClass("max-h-[40%]", "shrink-0", "overflow-y-auto");
  });
});
