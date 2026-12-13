import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Modal } from "../../ui";

describe("Modal layout", () => {
  it("keeps header and footer outside the scrolling body", () => {
    render(
      <Modal open onClose={vi.fn()} title="Tall" footer={<button>Save</button>}>
        <p>long content</p>
      </Modal>,
    );
    const dialog = screen.getByRole("dialog");
    expect(dialog.className).toContain("flex-col");
    expect(dialog.className).toContain("max-h-[calc(100dvh-2rem)]");
    expect(dialog.className).not.toContain("overflow-y-auto");
    const body = screen.getByText("long content").parentElement!;
    expect(body.className).toContain("overflow-y-auto");
    expect(body.className).toContain("min-h-0");
    const heading = screen.getByText("Tall");
    const save = screen.getByText("Save");
    expect(body.contains(heading)).toBe(false);
    expect(body.contains(save)).toBe(false);
    expect(save.parentElement!.className).toContain("shrink-0");
    expect(screen.getByLabelText("Close").closest(".shrink-0")).not.toBeNull();
  });

  it("still closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <Modal open onClose={onClose} title="x">
        b
      </Modal>,
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
