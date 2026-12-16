import { fireEvent, render, screen } from "@testing-library/react";
import { useRef } from "react";
import { describe, expect, it, vi } from "vitest";
import { useOutsidePress } from "../../ui";

function Panel({
  onDismiss,
  enabled = true,
}: {
  onDismiss: () => void;
  enabled?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useOutsidePress({ insideRefs: [ref], onDismiss, enabled });
  return (
    <div>
      <div ref={ref}>
        <button type="button">inside</button>
      </div>
      <div
        data-testid="swallower"
        onPointerDown={(event) => {
          event.preventDefault();
          event.stopPropagation();
        }}
      />
    </div>
  );
}

describe("useOutsidePress", () => {
  it("dismisses on a press outside, even one that is prevented and stopped", () => {
    const onDismiss = vi.fn();
    render(<Panel onDismiss={onDismiss} />);

    fireEvent.pointerDown(screen.getByTestId("swallower"));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("ignores a press inside", () => {
    const onDismiss = vi.fn();
    render(<Panel onDismiss={onDismiss} />);

    fireEvent.pointerDown(screen.getByText("inside"));

    expect(onDismiss).not.toHaveBeenCalled();
  });

  it("dismisses on Escape and does nothing while disabled", () => {
    const onDismiss = vi.fn();
    const { rerender } = render(<Panel onDismiss={onDismiss} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onDismiss).toHaveBeenCalledTimes(1);

    rerender(<Panel onDismiss={onDismiss} enabled={false} />);
    fireEvent.pointerDown(document.body);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});

describe("useOutsidePress with modals", () => {
  function InModal({ onDismiss }: { onDismiss: () => void }) {
    const ref = useRef<HTMLDivElement>(null);
    useOutsidePress({ insideRefs: [ref], onDismiss });
    return (
      <div data-overlay-layer>
        <div role="dialog" aria-modal="true">
          <div ref={ref}>anchor</div>
          <p>elsewhere in the modal</p>
        </div>
      </div>
    );
  }

  it("treats a press elsewhere in a modal that contains the panel as outside", () => {
    const onDismiss = vi.fn();
    render(<InModal onDismiss={onDismiss} />);
    fireEvent.pointerDown(screen.getByText("elsewhere in the modal"));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("ignores a press in a modal stacked above the panel", () => {
    const onDismiss = vi.fn();
    render(
      <div>
        <Panel onDismiss={onDismiss} />
        <div role="dialog" aria-modal="true">
          <p>other modal</p>
        </div>
      </div>,
    );
    fireEvent.pointerDown(screen.getByText("other modal"));
    expect(onDismiss).not.toHaveBeenCalled();
  });
});
