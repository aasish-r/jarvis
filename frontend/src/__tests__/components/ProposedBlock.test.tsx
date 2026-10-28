import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProposedBlock } from "../../components/ProposedBlock";
import type { SuggestedBlock } from "../../types/planner";

function mockMatchMedia(reducedMotion: boolean) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: reducedMotion,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

function makeBlock(overrides: Partial<SuggestedBlock> = {}): SuggestedBlock {
  return {
    starts_at: "14:45",
    ends_at: "15:00",
    block_type: "focus",
    life_area: "work",
    task_ids: ["task-1"],
    ...overrides,
  };
}

const taskMap = { "task-1": "Write the spec" };

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((resolvePromise) => {
    resolve = resolvePromise;
  });
  return { promise, resolve };
}

function renderBlock(props: Partial<Parameters<typeof ProposedBlock>[0]> = {}) {
  return render(
    <ProposedBlock
      block={makeBlock()}
      index={0}
      status="pending"
      onAccept={vi.fn()}
      onReject={vi.fn()}
      taskMap={taskMap}
      {...props}
    />,
  );
}

describe("ProposedBlock", () => {
  beforeEach(() => mockMatchMedia(false));

  it("renders a short suggestion at grid height with one clipped line", () => {
    renderBlock();

    const cell = screen.getByRole("gridcell", {
      name: /Suggested: Write the spec, 14:45 – 15:00/,
    });
    expect(cell).toHaveStyle({ height: "24px" });
    expect(cell).toHaveTextContent("Write the spec");
    // The shared `lib/plannerSlots` formatter is the single source (en dash).
    expect(cell).toHaveTextContent("14:45 – 15:00");
    // Below the height threshold the chips are dropped (QA round 4 F-08), so
    // the content cannot spill into the next block.
    expect(cell).not.toHaveTextContent("Work");
  });

  it("keeps the full presentation for tall blocks and clips it", () => {
    renderBlock({
      block: makeBlock({ starts_at: "09:00", ends_at: "10:00" }),
    });

    const cell = screen.getByRole("gridcell");
    expect(cell).toHaveStyle({ height: "96px" });
    expect(cell).toHaveTextContent("focus");
    expect(cell).toHaveTextContent("Work");
    expect(cell.querySelector(".overflow-hidden")).not.toBeNull();
  });

  it("renders no AI badge on a pending suggestion", () => {
    renderBlock();

    expect(screen.queryByText("AI")).not.toBeInTheDocument();
  });

  it("is a draggable suggestion so the user can accept the task at another time", () => {
    renderBlock();

    const cell = screen.getByRole("gridcell", { name: /Drag to move/ });
    expect(cell).toHaveAttribute("aria-roledescription", "draggable");
    expect(cell.className).toContain("cursor-grab");
  });

  it("does not start a move drag from an accept/reject control", () => {
    renderBlock();

    fireEvent.mouseEnter(screen.getByRole("gridcell"));
    const accept = screen.getByRole("button", { name: "Accept" });
    const pointerDown = vi.fn();
    accept.addEventListener("pointerdown", pointerDown);
    fireEvent.pointerDown(accept);

    // The control's pointerdown stops before the draggable's sensor sees it.
    expect(pointerDown).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("gridcell").className).toContain("cursor-grab");
  });

  it("puts the accept/reject controls outside the clipped body so short-block clicks land", () => {
    renderBlock();

    const cell = screen.getByRole("gridcell");
    const clippedBody = cell.querySelector(".overflow-hidden");
    const accept = screen.getByRole("button", { name: "Accept" });

    // The regression: the controls used to live inside the overflow-hidden
    // body, and a short block clipped them under the grid rows/note (F-09).
    expect(clippedBody).not.toBeNull();
    expect(cell).toContainElement(accept);
    expect(clippedBody).not.toContainElement(accept);
  });

  it("shows horizontal controls that stay inside a 24px-tall block", () => {
    renderBlock();

    const controls = screen.getByTestId("accept-reject-controls");
    expect(controls.className).toContain("flex-row");
    expect(controls).toHaveStyle({ pointerEvents: "none", opacity: "0" });

    fireEvent.mouseEnter(screen.getByRole("gridcell"));

    expect(controls).toHaveStyle({ pointerEvents: "auto", opacity: "1" });
    expect(screen.getByRole("button", { name: "Accept" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  });

  it("uses the vertical control column on tall blocks", () => {
    renderBlock({
      block: makeBlock({ starts_at: "09:00", ends_at: "10:00" }),
    });

    expect(screen.getByTestId("accept-reject-controls").className).toContain(
      "flex-col",
    );
  });

  it("accepts and rejects from a real click, even on a short block", async () => {
    mockMatchMedia(true); // reduced motion: the decision fires immediately
    const onAccept = vi.fn();
    const onReject = vi.fn();
    renderBlock({ onAccept, onReject });

    fireEvent.mouseEnter(screen.getByRole("gridcell"));
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(onAccept).toHaveBeenCalledWith(0);

    // The accept is single-flight: wait for its round-trip before deciding the
    // (mock) block again, exactly as a real confirmed/unmounted block would.
    await act(async () => {});

    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onReject).toHaveBeenCalledWith(0);
  });

  it("shows the ✓ only once the parent confirms the slot", async () => {
    mockMatchMedia(false);
    vi.useFakeTimers();
    try {
      const onAccept = vi.fn();
      const view = renderBlock({ onAccept });

      fireEvent.mouseEnter(screen.getByRole("gridcell"));
      fireEvent.click(screen.getByRole("button", { name: "Accept" }));

      // The animation starts but nothing has been written yet.
      expect(onAccept).not.toHaveBeenCalled();
      expect(screen.queryByText("\u2713")).toBeNull();

      await act(async () => {
        vi.advanceTimersByTime(400);
      });
      expect(onAccept).toHaveBeenCalledWith(0);
      // The parent has not confirmed the accepted status yet.
      expect(screen.queryByText("\u2713")).toBeNull();

      view.rerender(
        <ProposedBlock
          block={makeBlock()}
          index={0}
          status="accepted"
          onAccept={onAccept}
          onReject={vi.fn()}
          taskMap={taskMap}
        />,
      );
      expect(screen.getByText("\u2713")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("submits an accept only once when the reduced-motion control is double-clicked", async () => {
    mockMatchMedia(true);
    const gate = deferred<void>();
    const onAccept = vi.fn(() => gate.promise);
    renderBlock({ onAccept });

    fireEvent.mouseEnter(screen.getByRole("gridcell"));
    const accept = screen.getByRole("button", { name: "Accept" });
    fireEvent.click(accept);
    fireEvent.click(accept);

    expect(onAccept).toHaveBeenCalledTimes(1);

    await act(async () => {
      gate.resolve();
      await gate.promise;
    });
  });

  it("locks the decision controls while another suggested write is in flight", () => {
    const onAccept = vi.fn();
    const onReject = vi.fn();
    renderBlock({ onAccept, onReject, acceptDisabled: true });

    fireEvent.mouseEnter(screen.getByRole("gridcell"));

    expect(screen.getByRole("button", { name: "Accept" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();

    fireEvent.keyDown(screen.getByRole("gridcell"), { key: "Enter" });
    expect(onAccept).not.toHaveBeenCalled();
  });

  it("keeps the keyboard affordance (Enter accepts, Delete rejects)", async () => {
    mockMatchMedia(true);
    const onAccept = vi.fn();
    const onReject = vi.fn();
    renderBlock({ onAccept, onReject });

    const cell = screen.getByRole("gridcell");
    fireEvent.keyDown(cell, { key: "Enter" });
    expect(onAccept).toHaveBeenCalledWith(0);

    // Enter's write owns the block until its round-trip settles.
    await act(async () => {});

    fireEvent.keyDown(cell, { key: "Delete" });
    expect(onReject).toHaveBeenCalledWith(0);
  });
});
