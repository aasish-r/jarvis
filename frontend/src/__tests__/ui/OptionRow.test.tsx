import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OptionRow } from "../../ui";

describe("OptionRow", () => {
  it("is a bordered picker row by default", () => {
    render(<OptionRow>Pick me</OptionRow>);
    expect(screen.getByRole("button", { name: "Pick me" }).className).toContain(
      "border",
    );
  });

  it("renders a flush list row that still activates", () => {
    const onClick = vi.fn();
    render(
      <OptionRow variant="flush" selected onClick={onClick}>
        Row
      </OptionRow>,
    );
    const row = screen.getByRole("button", { name: "Row" });
    expect(row.className).not.toContain("border");
    expect(row.className).toContain("bg-accent-gold-pale");
    fireEvent.click(row);
    expect(onClick).toHaveBeenCalled();
  });
});
