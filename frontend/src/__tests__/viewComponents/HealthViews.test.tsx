import type { ReactNode } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import {
  getViewComponent,
  registeredViewComponentIds,
} from "../../viewComponents/registry";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import "../../viewComponents";

vi.mock("../../api/fitness", () => ({
  getWeightSeries: vi.fn(async (window: string) => ({
    window,
    points: [
      { date: "2026-09-01", weight_kg: 82.0, ma7: null },
      { date: "2026-09-08", weight_kg: 80.5, ma7: 81.1 },
    ],
  })),
}));

function wrap(children: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("Health View Components", () => {
  it("registers each health view id", () => {
    const ids = registeredViewComponentIds();
    expect(ids).toEqual(
      expect.arrayContaining([
        "fitness.weight_trend",
        "fitness.deficit",
        "nutrition.log",
        "sleep.summary",
        "mental.mood",
      ]),
    );
    expect(getViewComponent("fitness.weight_trend")).toBeDefined();
  });

  it("renders the deficit summary supplied by Conversation", () => {
    render(
      <ViewComponentHost
        componentId="fitness.deficit"
        payload={{
          window: "7d",
          summary: {
            total_kcal: 1240,
            fat_kg: 0.16,
            from_diet: 860,
            from_workouts: 380,
          },
        }}
      />,
    );

    expect(screen.getByTestId("deficit-view")).toHaveTextContent("1,240");
    expect(screen.getByTestId("deficit-view")).toHaveTextContent("kcal saved");
    expect(screen.getByTestId("deficit-view")).toHaveTextContent("860 kcal");
  });

  it("renders the interactive weight trend with axes and window toggles", async () => {
    render(
      wrap(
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
      ),
    );

    expect(screen.getByTestId("weight-trend-view")).toBeInTheDocument();
    expect(await screen.findByTestId("weight-line")).toBeInTheDocument();
    expect(screen.getByTestId("weight-y-axis")).toBeInTheDocument();
    expect(screen.getByTestId("weight-x-axis")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "90d" })).toBeInTheDocument();
  });

  it("shows a tooltip on hover", async () => {
    render(
      wrap(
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
      ),
    );

    await screen.findByTestId("weight-line");
    fireEvent.mouseEnter(screen.getAllByTestId("weight-hit")[1]);

    expect(await screen.findByTestId("weight-tooltip")).toHaveTextContent(
      "80.5 kg",
    );
  });

  it("fetches points when the view payload has none", async () => {
    render(
      wrap(
        <ViewComponentHost
          componentId="fitness.weight_trend"
          payload={{ window: "30d" }}
        />,
      ),
    );

    // The second, data-less view reference is no longer a dead link: the
    // component loads the series itself.
    expect(await screen.findByTestId("weight-line")).toBeInTheDocument();
  });

  it("switches the window and refetches", async () => {
    const { getWeightSeries } = await import("../../api/fitness");
    render(
      wrap(
        <ViewComponentHost
          componentId="fitness.weight_trend"
          payload={{ window: "30d" }}
        />,
      ),
    );

    await screen.findByTestId("weight-line");
    fireEvent.click(screen.getByRole("button", { name: "90d" }));

    expect(getWeightSeries).toHaveBeenLastCalledWith("90d");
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
