import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FitnessHeader } from "../../components/FitnessHeader";

describe("FitnessHeader", () => {
  it("renders the Physical Health shell with Fitness and Issues tabs", () => {
    render(<FitnessHeader tab="fitness" onTabChange={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "Physical Health" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /^fitness$/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^issues$/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^mental$/i })).not.toBeInTheDocument();
  });

  it("calls onTabChange when Issues clicked", () => {
    const onTabChange = vi.fn();
    render(<FitnessHeader tab="fitness" onTabChange={onTabChange} />);
    fireEvent.click(screen.getByRole("button", { name: /^issues$/i }));
    expect(onTabChange).toHaveBeenCalledWith("issues");
  });
});
