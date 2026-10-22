import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DailyReflection } from "../../components/DailyReflection";

describe("DailyReflection", () => {
  it("renders the stored narrative and question", () => {
    render(
      <DailyReflection
        reflection={{
          id: "daily-1",
          date: "2026-08-02",
          narrative: "You came back after the interruption.",
          reflection_question: "What helped you restart?",
          push_level_used: 2,
          generated_at: "2026-08-02T16:30:00Z",
        }}
      />,
    );

    expect(screen.getByText("Your day")).toBeInTheDocument();
    expect(
      screen.getByText("You came back after the interruption."),
    ).toBeInTheDocument();
    expect(screen.getByText("What helped you restart?")).toBeInTheDocument();
  });
});
