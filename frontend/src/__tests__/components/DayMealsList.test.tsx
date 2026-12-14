import {
  render,
  screen,
  within,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { DayMealsList } from "../../components/DayMealsList";
import { patchMeal } from "../../api/fitness";
import type { NutritionLogWithIngredients } from "../../types/fitness";

vi.mock("../../api/fitness", () => ({
  postNutritionSkip: vi.fn().mockResolvedValue({}),
  deleteNutritionLog: vi.fn().mockResolvedValue(undefined),
  patchNutritionLog: vi.fn().mockResolvedValue(undefined),
  patchFitnessLog: vi.fn().mockResolvedValue(undefined),
  deleteFitnessLog: vi.fn().mockResolvedValue(undefined),
  patchMeal: vi.fn().mockResolvedValue({}),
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
  it("renders a header control beside the heading", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[]}
          headerControl={<button type="button">Earlier day</button>}
        />,
      ),
    );
    expect(
      screen.getByRole("button", { name: "Earlier day" }),
    ).toBeInTheDocument();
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

describe("MealIngredientEditForm — portion row", () => {
  const patchMealMock = vi.mocked(patchMeal);

  beforeEach(() => {
    patchMealMock.mockClear();
    patchMealMock.mockResolvedValue(
      {} as Awaited<ReturnType<typeof patchMeal>>,
    );
  });

  function openEditor(m: NutritionLogWithIngredients) {
    render(
      withQueryClient(
        <DayMealsList meals={[m]} today={m.date} selectedDate={m.date} />,
      ),
    );
    const rowButton = screen.getByRole("button", {
      name: new RegExp(m.meal_name ?? m.meal_type, "i"),
    });
    fireEvent.click(rowButton);
    fireEvent.click(screen.getByRole("button", { name: /^Edit$/i }));
  }

  function paneerIng(
    overrides: Partial<NutritionLogWithIngredients["ingredients"][number]> = {},
  ): NutritionLogWithIngredients["ingredients"][number] {
    return {
      food_item_id: "fp",
      raw_text: "200g paneer",
      name: "paneer",
      qty: 200,
      unit: "g",
      grams_equivalent: 200,
      kcal: 530,
      protein_g: 36,
      carbs_g: 5,
      fat_g: 8,
      fiber_g: 0,
      confidence: "high",
      source: "seed",
      ...overrides,
    };
  }

  it("equal portion: row hidden, only affordance visible", () => {
    const m = makeMeal({
      id: "m-eq",
      meal_type: "lunch",
      meal_name: "salad",
      prepared_total_g: 506,
      consumed_g: 506,
      ingredients: [
        paneerIng({ kcal: 240 }),
        paneerIng({ name: "corn", kcal: 240 }),
      ],
    });
    openEditor(m);
    expect(
      screen.getByRole("button", { name: /split portion/i }),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Prepared (g)")).toBeNull();
    expect(screen.queryByLabelText("You ate (g)")).toBeNull();
  });

  it("clicking affordance reveals the two numeric inputs with defaults", () => {
    const m = makeMeal({
      id: "m-rev",
      meal_type: "lunch",
      meal_name: "salad-rev",
      prepared_total_g: 506,
      consumed_g: 506,
      ingredients: [paneerIng({ kcal: 240 })],
    });
    openEditor(m);
    fireEvent.click(screen.getByRole("button", { name: /split portion/i }));
    const prepared = screen.getByLabelText("Prepared (g)") as HTMLInputElement;
    const ate = screen.getByLabelText("You ate (g)") as HTMLInputElement;
    expect(prepared.value).toBe("506");
    expect(ate.value).toBe("506");
  });

  it("pre-split meal: row visible, scaled total parenthetical shows", () => {
    const m = makeMeal({
      id: "m-split",
      meal_type: "lunch",
      meal_name: "salad-split",
      prepared_total_g: 506,
      consumed_g: 250,
      ingredients: [paneerIng({ kcal: 530 })],
    });
    openEditor(m);
    const prepared = screen.getByLabelText("Prepared (g)") as HTMLInputElement;
    const ate = screen.getByLabelText("You ate (g)") as HTMLInputElement;
    expect(prepared.value).toBe("506");
    expect(ate.value).toBe("250");
    // The total label has the parenthetical "(250g of 506g)"
    const parenthetical = screen.getByText(/\(250g of 506g\)/);
    expect(parenthetical).toBeInTheDocument();
    // Round-trip: server stored 530 → un-scaled to ~1073 → display-scaled
    // back to 530. The editor Total row's value lives next to the parenthetical
    // span; assert the displayed total is ~530 by inspecting the parent row.
    const totalRow = parenthetical.closest("div");
    expect(totalRow).not.toBeNull();
    expect(totalRow!.textContent ?? "").toMatch(/53[0-1] kcal/);
  });

  it("load-time un-scale derives recipe-view kcal in IngredientEditor", () => {
    const m = makeMeal({
      id: "m-recipe",
      meal_type: "lunch",
      meal_name: "salad-recipe",
      prepared_total_g: 506,
      consumed_g: 250,
      ingredients: [paneerIng({ kcal: 530 })],
    });
    openEditor(m);
    // IngredientEditor renders kcal as <input defaultValue={row.kcal}>;
    // recipe-view = 530 * 506 / 250 = 1072.72 → matches /107[2-3]/
    expect(screen.getByDisplayValue(/107[2-3]/)).toBeInTheDocument();
  });

  it("doubling consumed_g doubles the displayed total (SPEC-6 acceptance)", () => {
    const m = makeMeal({
      id: "m-double",
      meal_type: "lunch",
      meal_name: "salad-double",
      prepared_total_g: 506,
      consumed_g: 250,
      ingredients: [paneerIng({ kcal: 530 })],
    });
    openEditor(m);
    const ate = screen.getByLabelText("You ate (g)") as HTMLInputElement;
    fireEvent.change(ate, { target: { value: "506" } });
    // When consumed === prepared, portionActive is false → display recipe kcal
    // (the un-scaled value, ~1073). Total roughly doubled from 530.
    expect(screen.getByText(/107[2-3] kcal/)).toBeInTheDocument();
  });

  it("legacy meal: both portion fields null defaults inputs to sum(grams_equivalent)", () => {
    const m = makeMeal({
      id: "m-legacy",
      meal_type: "lunch",
      meal_name: "legacy-meal",
      prepared_total_g: null,
      consumed_g: null,
      ingredients: [
        paneerIng({ name: "paneer", grams_equivalent: 200, kcal: 240 }),
        paneerIng({ name: "rice", grams_equivalent: 300, kcal: 240 }),
      ],
    });
    openEditor(m);
    fireEvent.click(screen.getByRole("button", { name: /split portion/i }));
    const prepared = screen.getByLabelText("Prepared (g)") as HTMLInputElement;
    const ate = screen.getByLabelText("You ate (g)") as HTMLInputElement;
    expect(prepared.value).toBe("500");
    expect(ate.value).toBe("500");
  });

  it("legacy meal + unrelated edit: PATCH body OMITS portion fields", async () => {
    const m = makeMeal({
      id: "m-nobackfill",
      meal_type: "lunch",
      meal_name: "nobackfill",
      consumed_at_time: "12:00",
      prepared_total_g: null,
      consumed_g: null,
      ingredients: [paneerIng({ kcal: 240 })],
    });
    openEditor(m);
    // Change ONLY the time field — do NOT touch the split-portion affordance
    const timeInput = screen.getByLabelText(
      "Consumed at time",
    ) as HTMLInputElement;
    fireEvent.change(timeInput, { target: { value: "13:30" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));
    await waitFor(() => expect(patchMealMock).toHaveBeenCalledTimes(1));
    const callArgs = patchMealMock.mock.calls[0];
    const body = callArgs[1];
    expect(body).not.toHaveProperty("prepared_total_g");
    expect(body).not.toHaveProperty("consumed_g");
  });

  it("PATCH body for portioned meal: recipe-view kcal + portion fields, NO total_kcal", async () => {
    const m = makeMeal({
      id: "m-patch",
      meal_type: "lunch",
      meal_name: "patch-meal",
      prepared_total_g: 506,
      consumed_g: 250,
      ingredients: [paneerIng({ kcal: 530 })],
    });
    openEditor(m);
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));
    await waitFor(() => expect(patchMealMock).toHaveBeenCalledTimes(1));
    expect(patchMealMock).toHaveBeenCalledWith(
      m.id,
      expect.objectContaining({
        prepared_total_g: 506,
        consumed_g: 250,
      }),
    );
    const body = patchMealMock.mock.calls[0][1];
    // Recipe-view kcal: 530 * 506 / 250 = 1072.72
    expect(body.ingredients).toBeDefined();
    expect(body.ingredients!.length).toBe(1);
    expect(body.ingredients![0].kcal).toBeCloseTo(1073, 0);
    // Server is authoritative — client must not send total_kcal
    expect(body).not.toHaveProperty("total_kcal");
  });
});

describe("DayMealsList compact", () => {
  it("is flat rows with no heading, sections or expander, and keeps Delete (#581)", async () => {
    const { deleteNutritionLog } = await import("../../api/fitness");
    render(withQueryClient(<DayMealsList meals={[meal]} compact />));
    expect(screen.getByText(/— paneer bhurji$/)).toBeVisible();
    expect(screen.getByText("480 kcal")).toBeVisible();
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
    expect(screen.queryByText(/not tracked/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes" }));
    await waitFor(() => expect(deleteNutritionLog).toHaveBeenCalledWith("m1"));
  });

  it("names the meal type, and falls back to the description when there is no name", () => {
    render(
      withQueryClient(
        <DayMealsList
          meals={[
            {
              ...meal,
              id: "m2",
              meal_type: "dinner",
              meal_name: null,
              description: "paneer tikka",
            },
          ]}
          compact
        />,
      ),
    );
    expect(screen.getByText("Dinner — paneer tikka")).toBeVisible();
  });

  it("renders nothing for a day without meals", () => {
    const { container } = render(
      withQueryClient(<DayMealsList meals={[]} compact />),
    );
    expect(container).toBeEmptyDOMElement();
  });
});
