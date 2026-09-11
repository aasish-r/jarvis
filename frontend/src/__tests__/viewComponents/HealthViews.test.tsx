import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  getViewComponent,
  registeredViewComponentIds,
} from "../../viewComponents/registry";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import "../../viewComponents";

describe("Health View Components", () => {
  it("registers each health view id", () => {
    const ids = registeredViewComponentIds();
    expect(ids).toEqual(
      expect.arrayContaining([
        "fitness.weight_trend",
        "nutrition.log",
        "sleep.summary",
        "mental.mood",
      ]),
    );
    expect(getViewComponent("fitness.weight_trend")).toBeDefined();
  });

  it("renders the weight trend from real points", () => {
    render(
      <ViewComponentHost
        componentId="fitness.weight_trend"
        payload={{
          window: "30d",
          points: [
            { date: "2026-09-01", weight_kg: 82.0, ma7: null },
            { date: "2026-09-08", weight_kg: 80.5, ma7: 81.1 },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("weight-trend-view")).toHaveTextContent(
      "80.5 kg",
    );
    expect(screen.getByTestId("weight-trend-line")).toBeInTheDocument();
  });

  it("renders the nutrition log from real meals", () => {
    render(
      <ViewComponentHost
        componentId="nutrition.log"
        payload={{
          date: "2026-09-11",
          meals: [
            {
              id: "m1",
              meal_type: "lunch",
              description: "Chicken salad",
              total_kcal: 450,
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("nutrition-log-view")).toHaveTextContent(
      "Chicken salad",
    );
    expect(screen.getByTestId("nutrition-log-view")).toHaveTextContent(
      "450 kcal",
    );
  });

  it("renders sleep from real logs", () => {
    render(
      <ViewComponentHost
        componentId="sleep.summary"
        payload={{
          logs: [
            {
              id: "s1",
              date: "2026-09-11",
              bed_time: "23:00",
              wake_time: "07:00",
              quality_score: 4,
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("sleep-view")).toHaveTextContent("quality 4/5");
    expect(screen.getByTestId("sleep-view")).toHaveTextContent("23:00");
  });

  it("renders mood from real logs", () => {
    render(
      <ViewComponentHost
        componentId="mental.mood"
        payload={{
          logs: [
            {
              id: "x1",
              date: "2026-09-11",
              session_type: "meditation",
              mood_score: 7,
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("mood-view")).toHaveTextContent("meditation");
    expect(screen.getByTestId("mood-view")).toHaveTextContent("mood 7/10");
  });
});
