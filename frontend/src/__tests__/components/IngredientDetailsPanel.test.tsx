import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { IngredientDetailsPanel } from "../../components/IngredientDetailsPanel";
import type { MealIngredient } from "../../types/fitness";

function ing(over: Partial<MealIngredient> = {}): MealIngredient {
  return {
    food_item_id: null,
    raw_text: "100ml cow milk",
    name: "cow milk",
    qty: 100,
    unit: "ml",
    grams_equivalent: 100,
    kcal: 67,
    protein_g: 3.4,
    carbs_g: 5.0,
    fat_g: 1.0,
    fiber_g: 0,
    confidence: "medium",
    source: "llm",
    ...over,
  };
}

describe("IngredientDetailsPanel", () => {
  it("populates macro inputs from the row", () => {
    render(
      <IngredientDetailsPanel
        row={ing()}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/protein/i)).toHaveValue(3.4);
    expect(screen.getByLabelText(/carbs/i)).toHaveValue(5);
    expect(screen.getByLabelText(/fat/i)).toHaveValue(1);
    expect(screen.getByLabelText(/fiber/i)).toHaveValue(0);
  });

  it("save-as-my-food checkbox is unchecked by default", () => {
    render(
      <IngredientDetailsPanel
        row={ing()}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/save these values/i)).not.toBeChecked();
  });

  it("save-as-my-food disabled when grams_equivalent is null", () => {
    render(
      <IngredientDetailsPanel
        row={ing({ grams_equivalent: null })}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/save these values/i)).toBeDisabled();
  });

  it("save-as-my-food disabled when grams_equivalent is 0", () => {
    render(
      <IngredientDetailsPanel
        row={ing({ grams_equivalent: 0 })}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/save these values/i)).toBeDisabled();
  });

  it("Save fires onSave with edited macros and saveAsMyFood=false by default", () => {
    const onSave = vi.fn();
    render(
      <IngredientDetailsPanel row={ing()} onSave={onSave} onCancel={vi.fn()} />,
    );
    fireEvent.change(screen.getByLabelText(/protein/i), {
      target: { value: "4.2" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave).toHaveBeenCalledWith({
      rowPatch: {
        protein_g: 4.2,
        carbs_g: 5.0,
        fat_g: 1.0,
        fiber_g: 0,
        grams_equivalent: 100,
      },
      saveAsMyFood: false,
    });
  });

  it("Save with checkbox on fires onSave with saveAsMyFood=true", () => {
    const onSave = vi.fn();
    render(
      <IngredientDetailsPanel row={ing()} onSave={onSave} onCancel={vi.fn()} />,
    );
    fireEvent.click(screen.getByLabelText(/save these values/i));
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave.mock.calls[0][0].saveAsMyFood).toBe(true);
  });

  it("Cancel fires onCancel only, no onSave", () => {
    const onSave = vi.fn();
    const onCancel = vi.fn();
    render(
      <IngredientDetailsPanel
        row={ing()}
        onSave={onSave}
        onCancel={onCancel}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onCancel).toHaveBeenCalled();
    expect(onSave).not.toHaveBeenCalled();
  });

  it("empty macro input is treated as null", () => {
    const onSave = vi.fn();
    render(
      <IngredientDetailsPanel row={ing()} onSave={onSave} onCancel={vi.fn()} />,
    );
    const fiber = screen.getByLabelText(/fiber/i);
    fireEvent.change(fiber, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave.mock.calls[0][0].rowPatch.fiber_g).toBeNull();
  });

  it("checkbox label includes the row's food name", () => {
    render(
      <IngredientDetailsPanel
        row={ing({ name: "cow milk" })}
        onSave={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(screen.getByText(/"cow milk"/)).toBeInTheDocument();
  });
});
