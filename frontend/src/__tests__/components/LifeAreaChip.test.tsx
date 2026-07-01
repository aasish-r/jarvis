import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LifeAreaChip } from "../../components/LifeAreaChip";

describe("LifeAreaChip", () => {
  it("renders a work label", () => {
    render(<LifeAreaChip lifeArea="work" />);

    expect(screen.getByText("Work")).toBeInTheDocument();
  });

  it("renders a personal label", () => {
    render(<LifeAreaChip lifeArea="personal" />);

    expect(screen.getByText("Personal")).toBeInTheDocument();
  });
});
