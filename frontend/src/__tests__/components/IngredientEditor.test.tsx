import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { IngredientEditor } from "../../components/IngredientEditor";
import type { MealIngredient } from "../../types/fitness";

vi.mock("../../api/foods", () => ({
  searchFoods: vi.fn(async () => ({ items: [] })),
  saveUserFoodCorrection: vi.fn(async () => ({
    id: "uf1",
    name: "cow milk",
    serving_weight_g: 100,
    kcal_per_100g: 42,
    protein_g_per_100g: 3.4,
    carbs_g_per_100g: 5,
    fat_g_per_100g: 1,
    fiber_g_per_100g: 0,
    source: "user",
    confidence: "high",
    created_by: "u1",
  })),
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

  it("inline kcal blur fires onChange with new kcal and user_edited", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    const kcal = screen.getByLabelText(/kcal/i);
    fireEvent.change(kcal, { target: { value: "180" } });
    fireEvent.blur(kcal);
    const last = onChange.mock.calls.at(-1)![0] as MealIngredient[];
    expect(last[0].kcal).toBe(180);
    expect(last[0].user_edited).toBe(true);
  });

  it("inline kcal rejects negative values", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    const kcal = screen.getByLabelText(/kcal/i);
    fireEvent.change(kcal, { target: { value: "-10" } });
    fireEvent.blur(kcal);
    // No onChange beyond pre-existing ones from the row's mount
    const last = onChange.mock.calls.at(-1);
    if (last) {
      const rows = last[0] as MealIngredient[];
      expect(rows[0].kcal).toBeGreaterThanOrEqual(0);
    }
  });

  it("renders '★ my food' tag for user-source rows", () => {
    render(
      wrap(
        <IngredientEditor
          ingredients={[ing({ source: "user", food_item_id: "uf1" })]}
          onChange={vi.fn()}
        />,
      ),
    );
    expect(screen.getByText(/★ my food/i)).toBeInTheDocument();
  });

  it("renders source label for non-user rows", () => {
    render(wrap(<IngredientEditor ingredients={[ing()]} onChange={vi.fn()} />));
    expect(screen.getByText(/^seed$/i)).toBeInTheDocument();
    expect(screen.queryByText(/★ my food/i)).not.toBeInTheDocument();
  });

  it("clicking Edit opens the details panel for that row only", () => {
    render(
      wrap(
        <IngredientEditor
          ingredients={[ing({ name: "cow milk" }), ing({ name: "paneer" })]}
          onChange={vi.fn()}
        />,
      ),
    );
    const editButtons = screen.getAllByRole("button", { name: /edit/i });
    fireEvent.click(editButtons[0]);
    // Panel for first row visible
    expect(screen.getByText(/"cow milk"/)).toBeInTheDocument();
    // Second row's panel not yet open
    expect(screen.queryByText(/"paneer"/)).not.toBeInTheDocument();
  });

  it("opening another row's panel collapses the first", () => {
    render(
      wrap(
        <IngredientEditor
          ingredients={[ing({ name: "cow milk" }), ing({ name: "paneer" })]}
          onChange={vi.fn()}
        />,
      ),
    );
    const editButtons = screen.getAllByRole("button", { name: /edit/i });
    fireEvent.click(editButtons[0]);
    fireEvent.click(editButtons[1]);
    expect(screen.queryByText(/"cow milk"/)).not.toBeInTheDocument();
    expect(screen.getByText(/"paneer"/)).toBeInTheDocument();
  });

  it("panel Save without checkbox calls onChange and does not call API", async () => {
    const { saveUserFoodCorrection } = await import("../../api/foods");
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.change(screen.getByLabelText(/protein/i), {
      target: { value: "42" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    const last = onChange.mock.calls.at(-1)![0] as MealIngredient[];
    expect(last[0].protein_g).toBe(42);
    expect(saveUserFoodCorrection).not.toHaveBeenCalled();
  });

  it("panel Save with checkbox posts per-100g derived values", async () => {
    const { saveUserFoodCorrection } = await import("../../api/foods");
    const onChange = vi.fn();
    // 200g paneer at 216 kcal → 108 kcal/100g
    render(
      wrap(
        <IngredientEditor
          ingredients={[
            ing({
              name: "paneer",
              grams_equivalent: 200,
              kcal: 216,
              protein_g: 36,
              carbs_g: 5,
              fat_g: 8,
              fiber_g: 0,
            }),
          ]}
          onChange={onChange}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.click(screen.getByLabelText(/save these values/i));
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(saveUserFoodCorrection).toHaveBeenCalledWith({
      name: "paneer",
      kcal_per_100g: 108,
      protein_g_per_100g: 18,
      carbs_g_per_100g: 2.5,
      fat_g_per_100g: 4,
      fiber_g_per_100g: 0,
    });
  });

  it("panel Cancel does not fire onChange", () => {
    const onChange = vi.fn();
    render(
      wrap(<IngredientEditor ingredients={[ing()]} onChange={onChange} />),
    );
    onChange.mockClear();
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.change(screen.getByLabelText(/protein/i), {
      target: { value: "42" },
    });
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("after successful save-as-my-food, row source flips to user", async () => {
    const { saveUserFoodCorrection } = await import("../../api/foods");
    (
      saveUserFoodCorrection as unknown as ReturnType<typeof vi.fn>
    ).mockResolvedValueOnce({
      id: "newuf",
      name: "cow milk",
      serving_weight_g: 100,
      kcal_per_100g: 42,
      protein_g_per_100g: 3.4,
      carbs_g_per_100g: 5,
      fat_g_per_100g: 1,
      fiber_g_per_100g: 0,
      source: "user",
      confidence: "high",
      created_by: "u1",
    });
    const onChange = vi.fn();
    render(
      wrap(
        <IngredientEditor
          ingredients={[
            ing({ name: "cow milk", food_item_id: null, source: "llm" }),
          ]}
          onChange={onChange}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /edit/i }));
    fireEvent.click(screen.getByLabelText(/save these values/i));
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    // Wait for the async save to settle
    await screen.findByText(/★ my food/i);
    const last = onChange.mock.calls.at(-1)![0] as MealIngredient[];
    expect(last[0].food_item_id).toBe("newuf");
    expect(last[0].source).toBe("user");
  });
});
