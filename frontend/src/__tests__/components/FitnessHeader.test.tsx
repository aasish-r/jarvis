import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FitnessHeader } from "../../components/FitnessHeader";

describe("FitnessHeader", () => {
  it("renders Physical and Mental tabs", () => {
    render(<FitnessHeader tab="physical" onTabChange={vi.fn()} />);
    expect(
      screen.getByRole("button", { name: /physical/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /mental/i })).toBeInTheDocument();
  });

  it("calls onTabChange when Mental clicked", () => {
    const onTabChange = vi.fn();
    render(<FitnessHeader tab="physical" onTabChange={onTabChange} />);
    fireEvent.click(screen.getByRole("button", { name: /mental/i }));
    expect(onTabChange).toHaveBeenCalledWith("mental");
  });
});
