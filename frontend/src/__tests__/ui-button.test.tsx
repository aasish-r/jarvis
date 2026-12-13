import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../ui";

describe("Button", () => {
  it("renders children and calls onClick", () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Save</Button>);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("disables and marks aria-busy while loading", () => {
    render(<Button loading>Thinking…</Button>);
    const button = screen.getByRole("button");
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
  });

  it("applies the variant token classes", () => {
    render(<Button variant="gold">Gold</Button>);
    expect(screen.getByRole("button").className).toContain(
      "bg-bg-button-primary",
    );
  });

  it("applies the gold-outline variant token classes", () => {
    render(<Button variant="gold-outline">Outline</Button>);
    expect(screen.getByRole("button").className).toContain(
      "border-accent-umber",
    );
  });
});
