import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Chip, LifeAreaChip } from "../ui";

describe("Chip", () => {
  it("renders its label with the variant classes", () => {
    render(<Chip variant="danger">high priority</Chip>);
    const chip = screen.getByText("high priority");
    expect(chip.className).toContain("bg-danger-bg");
    expect(chip.className).toContain("rounded-pill");
  });

  it("applies micro typography when requested", () => {
    render(<Chip micro>Task · 2m ago</Chip>);
    const chip = screen.getByText("Task · 2m ago");
    expect(chip.className).toContain("text-micro");
    expect(chip.className).toContain("uppercase");
    expect(chip.className).toContain("tracking-label");
  });

  it("renders life-area chips with semantic tokens", () => {
    render(<LifeAreaChip lifeArea="personal" />);
    const chip = screen.getByText("Personal");
    expect(chip.className).toContain("text-life-personal-text");
  });
});
