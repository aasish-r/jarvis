import type { ReactNode } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
import "../../viewComponents";

vi.mock("../../api/fitness", () => ({
  getWeightSeries: vi.fn(async (window: string) => ({ window, points: [] })),
}));

function renderView(
  componentId: string,
  payload: Record<string, unknown>,
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={qc}>
        <ViewActionsProvider value={actions}>{children}</ViewActionsProvider>
      </QueryClientProvider>
    );
  }
  render(
    <Wrapper>
      <ViewComponentHost componentId={componentId} payload={payload} />
    </Wrapper>,
  );
  return invokeAction;
}

describe("Fitness View Component inline logging", () => {
  it("declares its capability allowlist in the registry", () => {
    expect(
      getViewComponent("fitness.weight_trend")?.actions?.log_weight.capability,
    ).toBe("fitness.log_weight");
    expect(
      getViewComponent("fitness.deficit")?.actions?.log_workout.capability,
    ).toBe("fitness.log_workout");
    expect(getViewComponent("nutrition.log")?.actions?.log_meal.capability).toBe(
      "nutrition.log_meal",
    );
  });

  it("logs a weigh-in through the weight trend view", async () => {
    const invokeAction = renderView("fitness.weight_trend", { window: "30d" });

    fireEvent.change(screen.getByLabelText("Log today's weight (kg)"), {
      target: { value: "82.4" },
    });
    fireEvent.click(screen.getByTestId("weight-log-submit"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "fitness.weight_trend",
        "log_weight",
        { weight_kg: 82.4 },
      ),
    );
  });

  it("logs a meal through the nutrition log view", async () => {
    const invokeAction = renderView(
      "nutrition.log",
      { meals: [] },
      vi.fn(async () => ({
        status: "executed",
        views: [
          {
            component_id: "nutrition.log",
            title: "Nutrition log",
            params: {
              date: "2026-09-13",
              meals: [
                { id: "m1", meal_type: "lunch", description: "Chicken salad" },
              ],
            },
          },
        ],
      })),
    );

    fireEvent.change(screen.getByLabelText("Log a meal"), {
      target: { value: "Chicken salad" },
    });
    fireEvent.change(screen.getByLabelText("Meal type"), {
      target: { value: "lunch" },
    });
    fireEvent.click(screen.getByTestId("nutrition-log-submit"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("nutrition.log", "log_meal", {
        description: "Chicken salad",
        meal_type: "lunch",
      }),
    );
    expect(await screen.findByText("Chicken salad")).toBeInTheDocument();
  });

  it("logs a workout through the deficit view", async () => {
    const invokeAction = renderView("fitness.deficit", {
      window: "7d",
      summary: {
        total_kcal: 1240,
        fat_kg: 0.16,
        from_diet: 860,
        from_workouts: 380,
      },
    });

    fireEvent.change(screen.getByLabelText("Log activity"), {
      target: { value: "5k run" },
    });
    fireEvent.click(screen.getByTestId("deficit-log-submit"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "fitness.deficit",
        "log_workout",
        { log_type: "5k run" },
      ),
    );
  });
});
