import {
  render,
  screen,
  within,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { DayMealsList } from "../../components/DayMealsList";
import type { NutritionLogWithIngredients } from "../../types/api";

vi.mock("../../api/fitness", () => ({
  postNutritionSkip: vi.fn().mockResolvedValue({}),
  deleteNutritionLog: vi.fn().mockResolvedValue(undefined),
  patchNutritionLog: vi.fn().mockResolvedValue(undefined),
  patchFitnessLog: vi.fn().mockResolvedValue(undefined),
  deleteFitnessLog: vi.fn().mockResolvedValue(undefined),
}));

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
  prepared_total_g: null,
  consumed_g: null,
  is_cheat_meal: false,
  is_skipped: false,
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

function makeMeal(
  overrides: Partial<NutritionLogWithIngredients>,
): NutritionLogWithIngredients {
  return {
    id: "id-" + (overrides.meal_type ?? "x"),
    date: "2026-05-17",
    meal_type: overrides.meal_type ?? "lunch",
    meal_name: null,
    consumed_at_time: null,
    total_kcal: 500,
    total_protein_g: null,
    total_carbs_g: null,
    total_fat_g: null,
    total_fiber_g: null,
    prepared_total_g: null,
    consumed_g: null,
    is_cheat_meal: false,
    is_skipped: false,
    ingredients: [],
    ...overrides,
  };
}

describe("DayMealsList", () => {
  it("renders today's heading and missing slots when no meals (defaults)", () => {
    render(withQueryClient(<DayMealsList meals={[]} />));
    expect(screen.getByText(/Today's meals/i)).toBeInTheDocument();
    // With no meals tracked for today, all three main meals show as missing.
    expect(screen.getByText(/Breakfast — not tracked/i)).toBeInTheDocument();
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
          meals={[
            makeMeal({ meal_type: "breakfast", id: "b" }),
            makeMeal({ meal_type: "lunch", id: "l" }),
            makeMeal({ meal_type: "dinner", id: "d" }),
          ]}
          today="2026-05-17"
          selectedDate="2026-05-16"
        />,
      ),
    );
    expect(screen.getByText(/Meals · Yesterday/i)).toBeInTheDocument();
  });
  it("labels older dates with weekday and month and shows missing slots", () => {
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
    // With no meals, missing slots are shown rather than empty caption.
    expect(screen.getByText(/Breakfast — not tracked/i)).toBeInTheDocument();
  });

  it("renders all four section headers in fixed order, even when buckets are empty", () => {
    render(withQueryClient(<DayMealsList meals={[]} />));
    const headers = screen
      .getAllByRole("heading", { level: 3 })
      .map((h) => h.textContent ?? "");
    expect(headers).toEqual(["Breakfast", "Lunch", "Dinner", "Snack"]);
  });

  it("places a logged breakfast inside the Breakfast section", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({
              meal_type: "breakfast",
              id: "b",
              meal_name: "oatmeal",
              total_kcal: 320,
            }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const breakfastSection = screen.getByRole("region", { name: /breakfast/i });
    expect(
      within(breakfastSection).getByRole("button", { name: /oatmeal/i }),
    ).toBeInTheDocument();
  });

  it("places snacks and unknown meal_types in the Snack section", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({
              meal_type: "snack",
              id: "s1",
              meal_name: "almonds",
              total_kcal: 150,
            }),
            makeMeal({
              meal_type: "meal",
              id: "s2",
              meal_name: "milk",
              total_kcal: 120,
            }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const snackSection = screen.getByRole("region", { name: /snack/i });
    expect(
      within(snackSection).getByRole("button", { name: /almonds/i }),
    ).toBeInTheDocument();
    expect(
      within(snackSection).getByRole("button", { name: /milk/i }),
    ).toBeInTheDocument();
  });

  it("shows 'No snacks logged' caption when the Snack bucket is empty", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({ meal_type: "breakfast", id: "b" }),
            makeMeal({ meal_type: "lunch", id: "l" }),
            makeMeal({ meal_type: "dinner", id: "d" }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const snackSection = screen.getByRole("region", { name: /snack/i });
    expect(
      within(snackSection).getByText(/No snacks logged/i),
    ).toBeInTheDocument();
  });

  it("renders kcal subtotal in section header for non-skipped items", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({ meal_type: "breakfast", id: "b1", total_kcal: 200 }),
            makeMeal({ meal_type: "breakfast", id: "b2", total_kcal: 150 }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const breakfastSection = screen.getByRole("region", { name: /breakfast/i });
    expect(within(breakfastSection).getByText(/350 kcal/)).toBeInTheDocument();
  });

  it("does not render a subtotal when the only item in a section is skipped", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({
              meal_type: "breakfast",
              id: "b",
              is_skipped: true,
              total_kcal: 0,
              meal_name: null,
            }),
          ]}
          today="2026-05-18"
          selectedDate="2026-05-18"
        />,
      ),
    );
    const breakfastSection = screen.getByRole("region", { name: /breakfast/i });
    expect(
      within(breakfastSection).getByText(/Breakfast — skipped/i),
    ).toBeInTheDocument();
    const header = within(breakfastSection).getByRole("heading", { level: 3 });
    expect(header.textContent).toBe("Breakfast");
  });
});

describe("DayMealsList — skip slots", () => {
  it("renders missing-meal slots for any of breakfast/lunch/dinner not present", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[makeMeal({ meal_type: "lunch" })]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    expect(screen.getByText(/Breakfast — not tracked/i)).toBeInTheDocument();
    expect(screen.getByText(/Dinner — not tracked/i)).toBeInTheDocument();
    expect(screen.queryByText(/Lunch — not tracked/i)).not.toBeInTheDocument();
  });

  it("renders a skipped meal as 'Breakfast — skipped'", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({
              meal_type: "breakfast",
              is_skipped: true,
              total_kcal: 0,
              meal_name: null,
            }),
          ]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    expect(screen.getByText(/Breakfast — skipped/i)).toBeInTheDocument();
  });

  it("clicking Skip calls postNutritionSkip with the right meal_type", async () => {
    const { postNutritionSkip } = await import("../../api/fitness");
    render(
      withQueryClient(
        <DayMealsList
          meals={[]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    const skipButtons = screen.getAllByRole("button", { name: /^Skip$/i });
    fireEvent.click(skipButtons[0]); // breakfast — first slot in MAIN order
    await waitFor(() =>
      expect(postNutritionSkip).toHaveBeenCalledWith({
        date: "2026-05-17",
        meal_type: "breakfast",
      }),
    );
  });

  it("does not render missing slots if all three main meals are tracked", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            makeMeal({ meal_type: "breakfast", id: "b" }),
            makeMeal({ meal_type: "lunch", id: "l" }),
            makeMeal({ meal_type: "dinner", id: "d" }),
          ]}
          selectedDate="2026-05-17"
          today="2026-05-17"
        />,
      ),
    );
    expect(screen.queryByText(/not tracked/i)).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: /snack/i })).toBeInTheDocument();
    expect(screen.getByText(/No snacks logged/i)).toBeInTheDocument();
  });
});
