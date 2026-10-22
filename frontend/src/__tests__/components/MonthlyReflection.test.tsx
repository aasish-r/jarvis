import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MonthlyReflection } from "../../components/MonthlyReflection";

describe("MonthlyReflection", () => {
  it("renders the stored monthly detail", () => {
    render(
      <MonthlyReflection
        reflection={{
          id: "monthly-1",
          month_start: "2026-07-01",
          narrative: "July rewarded steadier mornings.",
          reflection_question: "What should August protect?",
          push_level_used: 2,
          generated_at: "2026-08-01T16:30:00Z",
        }}
      />,
    );

    expect(screen.getByText("Your month")).toBeInTheDocument();
    expect(
      screen.getByText("July rewarded steadier mornings."),
    ).toBeInTheDocument();
    expect(screen.getByText("What should August protect?")).toBeInTheDocument();
  });
});
