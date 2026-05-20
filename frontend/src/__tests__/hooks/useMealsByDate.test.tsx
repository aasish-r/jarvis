import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getMeals: vi.fn(async (date: string) => ({
    meals: [
      {
        id: "m1",
        date,
        meal_type: "dinner",
        meal_name: "paneer salad",
        consumed_at_time: null,
        total_kcal: 414.8,
        total_protein_g: null,
        total_carbs_g: null,
        total_fat_g: null,
        total_fiber_g: null,
        prepared_total_g: 501.5,
        consumed_g: 250,
        is_cheat_meal: false,
        is_skipped: false,
        ingredients: [
          {
            id: "i1",
            food_item_id: null,
            raw_text: "200g paneer",
            name: "paneer",
            qty: 200,
            unit: "g",
            grams_equivalent: 200,
            kcal: 207,
            protein_g: null,
            carbs_g: null,
            fat_g: null,
            fiber_g: null,
            confidence: "high",
            source: "seed",
          },
        ],
      },
    ],
  })),
}));

import { getMeals } from "../../api/fitness";
import { useMealsByDate } from "../../hooks/useMealsByDate";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useMealsByDate", () => {
  it("calls getMeals with the supplied date and returns the response", async () => {
    vi.mocked(getMeals).mockClear();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useMealsByDate("2026-05-19"), {
      wrapper: wrapper(qc),
    });
    await waitFor(() => expect(result.current.data).toBeDefined());
    expect(vi.mocked(getMeals)).toHaveBeenCalledTimes(1);
    expect(vi.mocked(getMeals)).toHaveBeenCalledWith("2026-05-19");
    expect(result.current.data?.meals).toHaveLength(1);
  });

  it("preserves the full NutritionLogWithIngredients shape (portion fields + ingredients)", async () => {
    vi.mocked(getMeals).mockClear();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useMealsByDate("2026-05-20"), {
      wrapper: wrapper(qc),
    });
    await waitFor(() => expect(result.current.data).toBeDefined());
    const meal = result.current.data!.meals[0];
    expect(meal.prepared_total_g).toBe(501.5);
    expect(meal.consumed_g).toBe(250);
    expect(meal.ingredients).toHaveLength(1);
    expect(meal.ingredients[0].name).toBe("paneer");
  });

  it("triggers a fresh getMeals call when the date arg changes", async () => {
    vi.mocked(getMeals).mockClear();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result, rerender } = renderHook(
      ({ date }: { date: string }) => useMealsByDate(date),
      {
        wrapper: wrapper(qc),
        initialProps: { date: "2026-05-19" },
      },
    );
    await waitFor(() => expect(result.current.data).toBeDefined());
    expect(vi.mocked(getMeals)).toHaveBeenCalledWith("2026-05-19");

    rerender({ date: "2026-05-20" });
    await waitFor(() =>
      expect(vi.mocked(getMeals)).toHaveBeenCalledWith("2026-05-20"),
    );
    expect(vi.mocked(getMeals).mock.calls.length).toBeGreaterThanOrEqual(2);
  });
});
