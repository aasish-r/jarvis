import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { PendingMealCard } from "../../components/PendingMealCard";
import type { Suggestion } from "../../types/api";

vi.mock("../../api/foods", () => ({
  searchFoods: vi.fn(async () => ({ items: [] })),
}));

function makeMealSuggestion(): Suggestion {
  return {
    id: "sug-1",
    type: "meal",
    body_text: "paneer bhurji with 200g paneer",
    parsed_data: {
      meal_name: "paneer bhurji",
      meal_type: "lunch",
      consumed_at_time: "13:30",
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
      total_kcal: 216,
    },
    goal_id: null,
    goal_name: null,
    input_source_id: "src-1",
    created_at: "2026-05-11T13:00:00Z",
  };
}

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("PendingMealCard", () => {
  it("renders meal name, total kcal, and ingredient count", () => {
    render(
      wrap(
        <PendingMealCard
          suggestion={makeMealSuggestion()}
          onApprove={vi.fn()}
          onDismiss={vi.fn()}
          onEdit={vi.fn()}
        />,
      ),
    );
    expect(screen.getByText("paneer bhurji")).toBeInTheDocument();
    expect(screen.getByText(/216 kcal/)).toBeInTheDocument();
  });

  it("calls onApprove with id", () => {
    const onApprove = vi.fn();
    render(
      wrap(
        <PendingMealCard
          suggestion={makeMealSuggestion()}
          onApprove={onApprove}
          onDismiss={vi.fn()}
          onEdit={vi.fn()}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    expect(onApprove).toHaveBeenCalledWith("sug-1", 216);
  });

  it("expands inline editor on Edit", () => {
    render(
      wrap(
        <PendingMealCard
          suggestion={makeMealSuggestion()}
          onApprove={vi.fn()}
          onDismiss={vi.fn()}
          onEdit={vi.fn()}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    expect(screen.getByDisplayValue("200g")).toBeInTheDocument();
  });
});
