import { render, screen } from "@testing-library/react";
import { CaloriesChip } from "../../components/CaloriesChip";

describe("CaloriesChip", () => {
  it("renders calories with flame icon", () => {
    render(
      <CaloriesChip
        calories={210}
        met={7.0}
        durationMinutes={30}
        source="table"
      />,
    );
    expect(screen.getByText(/~210 kcal/)).toBeInTheDocument();
  });

  it("returns null when calories is null", () => {
    const { container } = render(
      <CaloriesChip
        calories={null}
        met={null}
        durationMinutes={30}
        source={null}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("tooltip shows the math", () => {
    render(
      <CaloriesChip
        calories={210}
        met={7.0}
        durationMinutes={30}
        source="ai_fallback"
      />,
    );
    const chip = screen.getByText(/~210 kcal/).closest("span");
    expect(chip).toHaveAttribute(
      "title",
      "~210 kcal · 7 MET × 30 min (ai_fallback)",
    );
  });
});
