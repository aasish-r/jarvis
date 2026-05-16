import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DayMealsList } from "../../components/DayMealsList";
import type { NutritionLogWithIngredients } from "../../types/api";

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
  it("renders an empty caption when no meals", () => {
    render(<DayMealsList meals={[]} />);
    expect(screen.getByText(/Meals show up here/i)).toBeInTheDocument();
  });
  it("expands ingredients on click", () => {
    render(<DayMealsList meals={[meal]} />);
    expect(screen.queryByText("paneer")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /paneer bhurji/i }));
    expect(screen.getByText("paneer")).toBeInTheDocument();
  });
});
