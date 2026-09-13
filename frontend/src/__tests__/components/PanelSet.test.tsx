import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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
