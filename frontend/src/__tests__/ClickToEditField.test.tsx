import { fireEvent, render, screen } from "@testing-library/react";
import { useRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ClickToEditField } from "../components/ClickToEditField";

interface HarnessProps {
  initialValue: string;
  onCommit?: (v: string) => void;
  initialActive?: boolean;
  parentControlsActive?: boolean;
}

/**
 * Test harness that mirrors the parent ownership pattern: parent owns
 * `editingField` (modeled here as `active`) and toggles it on activation.
 */
function Harness({
  initialValue,
  onCommit,
  initialActive = false,
  parentControlsActive = true,
}: HarnessProps) {
  const [active, setActive] = useState(initialActive);
  const [value, setValue] = useState(initialValue);

  return (
    <ClickToEditField
      value={value}
      active={active}
      onActivate={() => {
        if (parentControlsActive) setActive(true);
      }}
      onCancel={() => setActive(false)}
      onCommit={async (v) => {
        setValue(v);
        setActive(false);
        if (onCommit) onCommit(v);
      }}
      renderDisplay={(v) => <span>{v}</span>}
      renderEdit={({ draft, setDraft, inputRef, commit, cancel }) => (
        <input
          ref={inputRef as React.RefObject<HTMLInputElement>}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Enter") commit();
            if (e.key === "Escape") cancel();
          }}
          data-testid="edit-input"
        />
      )}
    />
  );
}

describe("ClickToEditField", () => {
  it("renders display mode by default with dashed-underline hover cue", () => {
    render(<Harness initialValue="hello" />);
    const button = screen.getByRole("button");
    expect(button.textContent).toBe("hello");
    expect(button.className).toMatch(/border-dashed/);
  });

  it("clicking the display button switches to edit mode and focuses the input", () => {
    render(<Harness initialValue="hello" />);
    fireEvent.click(screen.getByRole("button"));
    const input = screen.getByTestId("edit-input") as HTMLInputElement;
    expect(document.activeElement).toBe(input);
  });

  it("pressing Enter in edit mode commits and switches back to display with new value", () => {
    const onCommit = vi.fn();
    render(<Harness initialValue="hello" onCommit={onCommit} />);
    fireEvent.click(screen.getByRole("button"));
    const input = screen.getByTestId("edit-input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "goodbye" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onCommit).toHaveBeenCalledWith("goodbye");
    expect(screen.getByRole("button").textContent).toBe("goodbye");
  });

  it("pressing Escape in edit mode does NOT commit and reverts to original value", () => {
    const onCommit = vi.fn();
    render(<Harness initialValue="hello" onCommit={onCommit} />);
    fireEvent.click(screen.getByRole("button"));
    const input = screen.getByTestId("edit-input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "stuff" } });
    fireEvent.keyDown(input, { key: "Escape" });
    expect(onCommit).not.toHaveBeenCalled();
    expect(screen.getByRole("button").textContent).toBe("hello");
  });

  it("blur in edit mode commits the typed value", () => {
    const onCommit = vi.fn();
    render(<Harness initialValue="hello" onCommit={onCommit} />);
    fireEvent.click(screen.getByRole("button"));
    const input = screen.getByTestId("edit-input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "blurred" } });
    fireEvent.blur(input);
    expect(onCommit).toHaveBeenCalledWith("blurred");
  });

  it("when active=false and user clicks display, calls onActivate but does NOT enter local edit mode if parent does not flip active", () => {
    const onActivate = vi.fn();

    function PassiveHarness() {
      const [value] = useState("hello");
      const inputRef = useRef<HTMLInputElement>(null);
      return (
        <ClickToEditField
          value={value}
          active={false}
          onActivate={onActivate}
          onCancel={() => undefined}
          onCommit={() => undefined}
          renderDisplay={(v) => <span>{v}</span>}
          renderEdit={() => (
            <input ref={inputRef} data-testid="edit-input" />
          )}
        />
      );
    }

    render(<PassiveHarness />);
    fireEvent.click(screen.getByRole("button"));
    expect(onActivate).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("edit-input")).not.toBeInTheDocument();
  });
});
