import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FitnessDayHeader } from "../../components/FitnessDayHeader";

describe("FitnessDayHeader", () => {
  it("renders the title, day line and a dot for logged days", () => {
    render(
      <FitnessDayHeader
        selectedDate="2026-09-20"
        today="2026-09-20"
        onSelectDate={vi.fn()}
        entryDates={new Set(["2026-09-16"])}
        digest="1,840 kcal eaten · 1 workout"
      />,
    );
    expect(
      screen.getByRole("heading", { name: "Physical" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Today · Sunday, Sep 20/)).toBeInTheDocument();
    expect(screen.getByText(/1,840 kcal eaten/)).toBeInTheDocument();
    expect(screen.getByTestId("date-2026-09-16").className).toContain(
      "bg-accent-gold-pale",
    );
  });

  it("shows back to today only when off today", () => {
    const { rerender } = render(
      <FitnessDayHeader
        selectedDate="2026-09-20"
        today="2026-09-20"
        onSelectDate={vi.fn()}
        entryDates={new Set()}
      />,
    );
    expect(screen.queryByText(/back to today/i)).not.toBeInTheDocument();

    rerender(
      <FitnessDayHeader
        selectedDate="2026-09-16"
        today="2026-09-20"
        onSelectDate={vi.fn()}
        entryDates={new Set()}
      />,
    );
    expect(screen.getByText(/back to today/i)).toBeInTheDocument();
  });
});
