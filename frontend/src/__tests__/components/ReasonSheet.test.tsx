import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ReasonSheet } from "../../components/ReasonSheet";

const onCancel = vi.fn();
const onConfirm = vi.fn();

function renderSheet(onConfirmFn = onConfirm) {
  render(
    <ReasonSheet
      open
      title="Why is it dropped?"
      onCancel={onCancel}
      onConfirm={onConfirmFn}
    />,
  );
}

describe("ReasonSheet", () => {
  it("offers the eight reasons in the design order, with no default", () => {
    renderSheet();
    const options = screen.getAllByRole("radio");
    expect(options).toHaveLength(8);
    expect(options.map((option) => option.textContent)).toEqual([
      expect.stringContaining("I forgot"),
      expect.stringContaining("Life got in the way"),
      expect.stringContaining("The step was too big"),
      expect.stringContaining("I didn't know where to start"),
      expect.stringContaining("I didn't want to"),
      expect.stringContaining("It doesn't matter any more"),
      expect.stringContaining("Things changed"),
      expect.stringContaining("I did something else instead"),
    ]);
    expect(
      options.every((o) => o.getAttribute("aria-checked") === "false"),
    ).toBe(true);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("writes nothing when backed out of", () => {
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalled();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("saves the chosen reason and optional note", () => {
    const onConfirmFn = vi.fn();
    renderSheet(onConfirmFn);
    fireEvent.click(screen.getByRole("radio", { name: /I forgot/ }));
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "left before the alarm" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onConfirmFn).toHaveBeenCalledWith("no-cue", "left before the alarm");
  });
});
