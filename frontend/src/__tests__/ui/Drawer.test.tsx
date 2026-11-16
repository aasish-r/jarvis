import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button, Drawer, Modal } from "../../ui";

function Harness({ onClose }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  return (
    <>
      <Button onClick={() => setOpen(true)}>Open drawer</Button>
      <Drawer
        open={open}
        onClose={() => {
          onClose?.();
          setOpen(false);
        }}
        title="Details"
      >
        <Button>First action</Button>
        <Button onClick={() => setConfirmOpen(true)}>Ask</Button>
      </Drawer>
      <Modal
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title="Sure?"
      >
        <Button>Yes</Button>
      </Modal>
    </>
  );
}

describe("Drawer", () => {
  it("is a labelled modal dialog", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Open drawer" }));
    const dialog = screen.getByRole("dialog", { name: "Details" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
  });

  it("moves focus in, traps Tab, and restores focus on close", () => {
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "Open drawer" });
    opener.focus();
    fireEvent.click(opener);

    const close = screen.getByRole("button", { name: "Close drawer" });
    expect(close).toHaveFocus();

    const last = screen.getByRole("button", { name: "Ask" });
    last.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(close).toHaveFocus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(last).toHaveFocus();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it("lets a dialog opened on top close alone on Escape", () => {
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    fireEvent.click(screen.getByRole("button", { name: "Open drawer" }));
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(screen.getByRole("dialog", { name: "Sure?" })).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(
      screen.queryByRole("dialog", { name: "Sure?" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Details" })).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes from the scrim", () => {
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    fireEvent.click(screen.getByRole("button", { name: "Open drawer" }));
    fireEvent.click(screen.getByTestId("drawer-scrim"));
    expect(onClose).toHaveBeenCalled();
  });
});
