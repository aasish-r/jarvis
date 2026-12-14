import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../hooks/useFitnessMutations", () => ({
  useDeleteFitnessLog: vi.fn(),
  usePatchFitnessLog: vi.fn(),
}));

import { DayWorkoutsList } from "../../components/DayWorkoutsList";
import { useDeleteFitnessLog } from "../../hooks/useFitnessMutations";

describe("DayWorkoutsList", () => {
  it("labels imported workouts and leaves their manual controls hidden", () => {
    render(
      <DayWorkoutsList
        workouts={[
          {
            id: "imported-1",
            log_type: "workout",
            exercise_name: "Walk",
            duration_minutes: 30,
            calories_burned: 120,
            calorie_source: "health_connect",
            notes: null,
            source_kind: "health_connect",
            source_label: "Health Connect",
            started_at: "2026-09-04T08:15:00",
          },
        ]}
      />,
    );
    expect(screen.getByText("Health Connect")).toBeVisible();
    expect(screen.getByText(/8:15 AM · 30 min/)).toBeVisible();
    expect(
      screen.queryByRole("button", { name: /edit/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /delete/i }),
    ).not.toBeInTheDocument();
  });
});

describe("DayWorkoutsList compact", () => {
  it("has no heading and renders nothing without workouts (#581)", () => {
    const { container } = render(<DayWorkoutsList workouts={[]} compact />);
    expect(container).toBeEmptyDOMElement();
  });

  it("keeps rows and Delete, without the heading (#581)", () => {
    vi.mocked(useDeleteFitnessLog).mockReturnValue({
      mutate: vi.fn(),
      isPending: false,
    } as never);
    render(
      <DayWorkoutsList
        compact
        workouts={[
          {
            id: "w1",
            log_type: "workout",
            exercise_name: "Run",
            duration_minutes: 30,
            calories_burned: 250,
            calorie_source: "user",
            notes: null,
            source_kind: "manual",
            source_label: null,
            started_at: null,
          } as never,
        ]}
      />,
    );
    expect(screen.getByText("Run")).toBeVisible();
    expect(screen.getByRole("button", { name: "Delete" })).toBeVisible();
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });
});
