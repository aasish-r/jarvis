import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../hooks/useFitnessMutations", () => ({
  useDeleteFitnessLog: vi.fn(),
  usePatchFitnessLog: vi.fn(),
}));

import { DayWorkoutsList } from "../../components/DayWorkoutsList";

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
