import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { IngredientEditor } from "../../components/IngredientEditor";
import type { MealIngredient } from "../../types/api";

vi.mock("../../api/foods", () => ({
  searchFoods: vi.fn(async () => ({ items: [] })),
}));

function ing(over: Partial<MealIngredient> = {}): MealIngredient {
  return {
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
    ...over,
  };
}

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("IngredientEditor", () => {
  it("renders a row per ingredient", () => {
    render(wrap(<IngredientEditor ingredients={[ing()]} onChange={vi.fn()} />));
    expect(screen.getByDisplayValue("paneer")).toBeInTheDocument();
    expect(screen.getByDisplayValue("200g")).toBeInTheDocument();
  });

  it("emits onChange when amount edited and parses", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    const amount = screen.getByDisplayValue("200g");
    fireEvent.change(amount, { target: { value: "150g" } });
    fireEvent.blur(amount);
    expect(onChange).toHaveBeenCalled();
    const last = onChange.mock.calls.at(-1)![0] as MealIngredient[];
    expect(last[0].qty).toBe(150);
    expect(last[0].unit).toBe("g");
  });

  it("shows witness-framed hint for invalid amount", () => {
    render(wrap(<IngredientEditor ingredients={[ing()]} onChange={vi.fn()} />));
    const amount = screen.getByDisplayValue("200g");
    fireEvent.change(amount, { target: { value: "a handful" } });
    fireEvent.blur(amount);
    expect(screen.getByText(/Try '200g' or '1 tbsp'/)).toBeInTheDocument();
  });

  it("invalid hint is muted, not red", () => {
    render(wrap(<IngredientEditor ingredients={[ing()]} onChange={vi.fn()} />));
    const amount = screen.getByDisplayValue("200g");
    fireEvent.change(amount, { target: { value: "a handful" } });
    fireEvent.blur(amount);
    const hint = screen.getByText(/Try '200g' or '1 tbsp'/);
    const cls = hint.getAttribute("class") ?? "";
    expect(cls).not.toMatch(/red/);
    expect(cls).toMatch(/text-text-muted|italic/);
  });

  it("shows '+ Add as new food' when search returns no results", async () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    const nameInput = screen.getByDisplayValue("paneer");
    fireEvent.focus(nameInput);
    fireEvent.change(nameInput, { target: { value: "obscure-food-xyz" } });
    expect(await screen.findByText(/\+ Add as new food/)).toBeInTheDocument();
    fireEvent.mouseDown(screen.getByText(/\+ Add as new food/));
    const updated = onChange.mock.calls.at(-1)![0] as { source: string }[];
    expect(updated[0].source).toBe("user");
  });

  it("adds and removes rows", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    fireEvent.click(screen.getByRole("button", { name: /add ingredient/i }));
    expect(onChange.mock.calls.at(-1)![0]).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: /remove/i })[0]);
    expect(onChange.mock.calls.at(-1)![0]).toHaveLength(1);
  });
});
