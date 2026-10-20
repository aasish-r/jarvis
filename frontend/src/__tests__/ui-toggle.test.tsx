import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Toggle } from "../ui";

describe("Toggle", () => {
  it("announces its state as a switch", () => {
    render(
      <Toggle
        checked={false}
        onChange={() => {}}
        label="Allow the coach to read journal"
      />,
    );

    const toggle = screen.getByRole("switch", {
      name: "Allow the coach to read journal",
    });
    expect(toggle).toHaveAttribute("aria-checked", "false");
  });

  it("requests the next state when activated", () => {
    const onChange = vi.fn();
    render(
      <Toggle
        checked
        onChange={onChange}
        label="Allow the coach to read journal"
      />,
    );

    fireEvent.click(screen.getByRole("switch"));
    expect(onChange).toHaveBeenCalledWith(false);
  });

  it("stays inert when disabled", () => {
    const onChange = vi.fn();
    render(<Toggle checked onChange={onChange} disabled label="Consent" />);

    fireEvent.click(screen.getByRole("switch"));
    expect(onChange).not.toHaveBeenCalled();
  });
});
