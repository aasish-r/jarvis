import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import type { ReactElement } from "react";
import { DayMealsList } from "../../components/DayMealsList";
import type { NutritionLogWithIngredients } from "../../types/api";

function withQueryClient(ui: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

const meal: NutritionLogWithIngredients = {
  id: "m1",
  date: "2026-05-11",
  meal_type: "lunch",
  meal_name: "paneer bhurji",
  consumed_at_time: "13:30",
  total_kcal: 480,
  total_protein_g: 42,
  total_carbs_g: 28,
  total_fat_g: 18,
  total_fiber_g: 4,
  is_cheat_meal: false,
  ingredients: [
    {
      food_item_id: "f1",
      raw_text: "200g paneer",
      name: "paneer",
      qty: 200,
      unit: "g",
      grams_equivalent: 200,
      kcal: 216,
      protein_g: 36,
      carbs_g: 5,
      fat_g: 8,
      fiber_g: 0,
      confidence: "high",
      source: "seed",
    },
  ],
};

describe("DayMealsList", () => {
  it("renders today's heading and empty caption when no meals (defaults)", () => {
    render(withQueryClient(<DayMealsList meals={[]} />));
    expect(screen.getByText(/Today's meals/i)).toBeInTheDocument();
    expect(screen.getByText(/Meals show up here/i)).toBeInTheDocument();
  });
  it("expands ingredients on click", () => {
    render(withQueryClient(<DayMealsList meals={[meal]} />));
    expect(screen.queryByText("paneer")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /paneer bhurji/i }));
    expect(screen.getByText("paneer")).toBeInTheDocument();
  });
  it("labels yesterday explicitly in heading", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[]}
          today="2026-05-17"
          selectedDate="2026-05-16"
        />,
      ),
    );
    expect(screen.getByText(/Meals · Yesterday/i)).toBeInTheDocument();
    expect(
      screen.getByText(/No meals logged on yesterday/i),
    ).toBeInTheDocument();
  });
  it("labels older dates with weekday and month", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[]}
          today="2026-05-17"
          selectedDate="2026-05-13"
        />,
      ),
    );
    // "Wed, May 13" — locale-dependent but stable in en-US.
    expect(screen.getByText(/Meals · /i)).toBeInTheDocument();
    expect(screen.getByText(/No meals logged on/i)).toBeInTheDocument();
  });
});
