import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MenuItem, Popover } from "../../ui";

describe("Popover", () => {
  it("keeps long unbroken content inside a viewport-bound panel", () => {
    const url = "https://example.com/" + "a".repeat(200);
    render(
      <Popover open onClose={vi.fn()} x={10} y={10} width={320}>
        <p>{url}</p>
      </Popover>,
    );
    const panel = screen.getByRole("menu");
    expect(panel.className).toContain("max-w-[calc(100vw-1rem)]");
    expect(panel.className).toContain("min-w-0");
    expect(panel.className).toContain("break-words");
    expect(panel.className).toContain("[overflow-wrap:anywhere]");
    expect(panel).toHaveTextContent(url);
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <Popover open onClose={onClose} x={0} y={0}>
        <MenuItem>One</MenuItem>
      </Popover>,
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("renders menu items as full-width 44px rows, danger in red text only", () => {
    render(
      <Popover open onClose={vi.fn()} x={0} y={0}>
        <MenuItem danger>Delete</MenuItem>
      </Popover>,
    );
    const item = screen.getByRole("menuitem", { name: "Delete" });
    expect(item.className).toContain("min-h-11");
    expect(item.className).toContain("w-full");
    expect(item.className).toContain("text-accent-red");
    expect(item.className).not.toContain("bg-accent-red");
  });
});

describe("Popover dismissal", () => {
  it("closes on a pointerdown the page stops and cancels", () => {
    const onClose = vi.fn();
    render(
      <div>
        <div
          data-testid="grid"
          onPointerDown={(event) => {
            event.preventDefault();
            event.stopPropagation();
          }}
        />
        <Popover open onClose={onClose} x={0} y={0}>
          <MenuItem>One</MenuItem>
        </Popover>
      </div>,
    );

    fireEvent.pointerDown(screen.getByTestId("grid"));
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.pointerDown(screen.getByRole("menuitem", { name: "One" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
