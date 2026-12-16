import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GridBlock } from "../../components/GridBlock";
import type { TimeBlockOut } from "../../types/planner";

const { toastMock } = vi.hoisted(() => ({ toastMock: vi.fn() }));
vi.mock("../../ui/useToast", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../ui/useToast")>();
  return { ...actual, useToast: () => toastMock };
});

const { cancelSlotMock } = vi.hoisted(() => ({
  cancelSlotMock: vi.fn(async () => ({})),
}));

vi.mock("../../api/planner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/planner")>();
  return { ...actual, cancelSlot: cancelSlotMock };
});

const drag = vi.hoisted(() => ({ disabled: false }));

vi.mock("@dnd-kit/core", () => ({
  useDraggable: (args: { disabled?: boolean }) => {
    drag.disabled = args.disabled ?? false;
    return {
      attributes: {},
      listeners: {},
      setNodeRef: vi.fn(),
      transform: null,
      isDragging: false,
    };
  },
}));

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation(() => ({
    matches: false,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

// happy-dom has no layout; the highlight effect scrolls the block into view.
Element.prototype.scrollIntoView = vi.fn();

const BEFORE_BLOCK = new Date("2026-07-03T08:00:00");
const AFTER_BLOCK = new Date("2026-07-03T12:00:00");

function makeBlock(
  status: TimeBlockOut["status"],
  overrides: Partial<TimeBlockOut> = {},
): TimeBlockOut {
  return {
    id: "b1",
    title: "Deep work",
    starts_at: "2026-07-03T09:00:00",
    ends_at: "2026-07-03T10:00:00",
    block_type: "focus",
    source: "manual",
    status,
    life_area: "personal",
    effort_category: null,
    notes: null,
    goal: null,
    tasks: [],
    ...overrides,
  };
}

describe("GridBlock status cue", () => {
  beforeEach(() => {
    drag.disabled = false;
    vi.mocked(Element.prototype.scrollIntoView).mockClear();
  });

  it("renders a disabled checkmark for done", () => {
    render(
      <GridBlock
        block={makeBlock("done")}
        type="task"
        gridStartHour={8}
        now={AFTER_BLOCK}
      />,
    );

    expect(screen.getByLabelText("Done")).toBeDisabled();
  });

  it("renders an unanswered planned block with the missed styling and completes it", () => {
    const onComplete = vi.fn();
    const { container } = render(
      <GridBlock
        block={makeBlock("planned")}
        type="task"
        gridStartHour={8}
        now={AFTER_BLOCK}
        onComplete={onComplete}
      />,
    );

    const block = container.firstChild as HTMLElement;
    expect(block.className).toMatch(/border-dashed/);
    expect(block).not.toHaveAttribute("data-highlighted");
    expect(screen.getByText("Deep work").className).toMatch(/line-through/);
    fireEvent.click(screen.getByLabelText("Mark missed as done"));
    expect(onComplete).toHaveBeenCalledWith("b1");
  });

  it("does not mark a planned block that has not ended yet", () => {
    const { container } = render(
      <GridBlock
        block={makeBlock("planned")}
        type="task"
        gridStartHour={8}
        now={BEFORE_BLOCK}
      />,
    );

    const block = container.firstChild as HTMLElement;
    expect(block.className).not.toMatch(/border-dashed/);
    expect(
      screen.queryByLabelText(/Mark missed as done/),
    ).not.toBeInTheDocument();
  });

  it("completes any block type from the tick", () => {
    const onComplete = vi.fn();
    render(
      <GridBlock
        block={makeBlock("planned", {
          block_type: "meeting",
          title: "Team sync",
        })}
        type="task"
        gridStartHour={8}
        now={BEFORE_BLOCK}
        onComplete={onComplete}
      />,
    );

    // Every block type in the workspace gets the one completion gesture.
    fireEvent.click(screen.getByLabelText("Mark as complete"));
    expect(onComplete).toHaveBeenCalledWith("b1");
  });
});

describe("GridBlock drag rule", () => {
  beforeEach(() => {
    drag.disabled = false;
  });

  it("a planned focus block is draggable", () => {
    render(
      <GridBlock
        block={makeBlock("planned", { block_type: "focus" })}
        type="task"
        now={BEFORE_BLOCK}
      />,
    );
    expect(drag.disabled).toBe(false);
  });

  it.each(["done", "cancelled", "in_progress"] as const)(
    "refuses to drag a %s focus block",
    (status) => {
      render(
        <GridBlock
          block={makeBlock(status, {
            block_type: "focus",
            ...(status === "in_progress" ? { ends_at: null } : {}),
          })}
          type="task"
          now={AFTER_BLOCK}
        />,
      );
      expect(drag.disabled).toBe(true);
    },
  );

  it.each(["focus", "meeting"] as const)(
    "a planned %s planner block is still draggable",
    (blockType) => {
      render(
        <GridBlock
          block={makeBlock("planned", { block_type: blockType })}
          type="task"
          now={BEFORE_BLOCK}
        />,
      );
      expect(drag.disabled).toBe(false);
      expect(screen.getByRole("gridcell").className).toMatch(/cursor-grab/);
    },
  );
});

function renderBlock(
  block: TimeBlockOut,
  props: Partial<ComponentProps<typeof GridBlock>> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <GridBlock block={block} type="task" now={BEFORE_BLOCK} {...props} />
    </QueryClientProvider>,
  );
  return { ...view, queryClient };
}

describe("GridBlock cancel X", () => {
  beforeEach(() => {
    cancelSlotMock.mockReset();
    cancelSlotMock.mockResolvedValue({});
  });

  it.each(["focus"] as const)(
    "shows the X on a %s block and opens the cancel popover without writing",
    (blockType) => {
      renderBlock(makeBlock("planned", { block_type: blockType }));

      const x = screen.getByRole("button", { name: "Cancel block" });
      fireEvent.click(x);

      expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();
      expect(cancelSlotMock).not.toHaveBeenCalled();
      expect(screen.getByRole("gridcell")).toBeInTheDocument();
    },
  );

  it.each(["meeting"] as const)("shows no X on a %s block", (blockType) => {
    renderBlock(makeBlock("planned", { block_type: blockType }));

    expect(
      screen.queryByRole("button", { name: "Cancel block" }),
    ).not.toBeInTheDocument();
  });

  it("hides the X while the block is running, done or already cancelled", () => {
    const { unmount } = renderBlock(
      makeBlock("in_progress", { block_type: "focus", ends_at: null }),
    );
    expect(
      screen.queryByRole("button", { name: "Cancel block" }),
    ).not.toBeInTheDocument();
    unmount();

    const done = renderBlock(makeBlock("done", { block_type: "focus" }));
    expect(
      screen.queryByRole("button", { name: "Cancel block" }),
    ).not.toBeInTheDocument();
    done.unmount();

    renderBlock(makeBlock("cancelled", { block_type: "focus" }));
    expect(
      screen.queryByRole("button", { name: "Cancel block" }),
    ).not.toBeInTheDocument();
  });

  it("writes nothing when the cancel popover is dismissed", () => {
    renderBlock(makeBlock("planned", { block_type: "focus" }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel block" }));
    expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();

    fireEvent.pointerDown(document.body);

    expect(cancelSlotMock).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cancel-popover")).not.toBeInTheDocument();
  });

  it("writes one planner cancel on commit", async () => {
    renderBlock(makeBlock("planned", { block_type: "focus" }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel block" }));
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(cancelSlotMock).toHaveBeenCalledWith("b1", {
        reason: undefined,
        scope: "this",
      }),
    );
  });

  it("does not open the editor when a reason chip is pressed", () => {
    renderBlock(makeBlock("planned", { block_type: "focus" }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel block" }));
    const forgot = screen.getByTestId("cancel-reason-no-cue");
    fireEvent.click(forgot);

    expect(forgot).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.queryByRole("dialog", { name: "Edit slot" }),
    ).not.toBeInTheDocument();
  });

  it("does not open the editor when the popover commits", async () => {
    renderBlock(makeBlock("planned", { block_type: "focus" }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel block" }));
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() => expect(cancelSlotMock).toHaveBeenCalled());
    expect(
      screen.queryByRole("dialog", { name: "Edit slot" }),
    ).not.toBeInTheDocument();
  });
});

describe("GridBlock planner-block edit gating", () => {
  it.each(["focus", "meeting"] as const)(
    "a planned %s block opens the editor on click",
    (blockType) => {
      const { unmount } = renderBlock(
        makeBlock("planned", { block_type: blockType }),
      );
      fireEvent.click(screen.getByRole("gridcell"));
      expect(
        screen.getByRole("dialog", { name: "Edit slot" }),
      ).toBeInTheDocument();
      unmount();
    },
  );

  it.each(["focus", "meeting"] as const)(
    "a planned %s block renders both resize handles",
    (blockType) => {
      const { unmount } = renderBlock(
        makeBlock("planned", { block_type: blockType }),
      );
      expect(
        screen.getAllByLabelText(/Resize block (start|end) time/),
      ).toHaveLength(2);
      unmount();
    },
  );

  it("keeps a done focus block click-to-editable but not draggable", () => {
    renderBlock(makeBlock("done", { block_type: "focus" }));
    fireEvent.click(screen.getByRole("gridcell"));
    expect(
      screen.getByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();
    expect(drag.disabled).toBe(true);
  });

  it("opens the content-only editor for a running focus session", () => {
    renderBlock(
      makeBlock("in_progress", {
        block_type: "focus",
        title: "Focus session",
        ends_at: null,
        tasks: [],
      }),
    );

    expect(screen.getByRole("gridcell").className).toMatch(/cursor-pointer/);

    fireEvent.click(screen.getByRole("gridcell"));

    expect(
      screen.getByRole("dialog", { name: "Focus session" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Search tasks")).toBeInTheDocument();
    expect(screen.queryByLabelText("Slot title")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Start time")).not.toBeInTheDocument();
    // The session still owns no drag/resize and no cancel control.
    expect(drag.disabled).toBe(true);
    expect(
      screen.queryByRole("button", { name: "Cancel slot" }),
    ).not.toBeInTheDocument();
  });

  it("links a task to the running session without writing its clock", () => {
    const onUpdate = vi.fn();
    const candidate = {
      id: "task-1",
      title: "Trip planning",
      priority: 2,
      effort_category: null,
      goal_id: null,
      due_date: null,
      estimated_minutes: 30,
      completed_at: null,
    };

    renderBlock(
      makeBlock("in_progress", {
        block_type: "focus",
        title: "Focus session",
        ends_at: null,
        tasks: [],
      }),
      { tasks: [candidate], onUpdate },
    );

    fireEvent.click(screen.getByRole("gridcell"));
    fireEvent.click(screen.getByRole("button", { name: /Trip planning/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith("b1", { task_ids: ["task-1"] });
    const call = onUpdate.mock.calls[0][1] as Record<string, unknown>;
    expect(call).not.toHaveProperty("starts_at");
    expect(call).not.toHaveProperty("ends_at");
  });

  it("closes the editor from its close control without re-opening it", () => {
    renderBlock(makeBlock("planned", { block_type: "focus" }));

    fireEvent.click(screen.getByRole("gridcell"));
    expect(
      screen.getByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close slot editor" }));

    expect(
      screen.queryByRole("dialog", { name: "Edit slot" }),
    ).not.toBeInTheDocument();
  });
});

describe("GridBlock deep-link highlight", () => {
  it("rings and scrolls the matching block into view", () => {
    render(
      <GridBlock
        block={makeBlock("planned")}
        type="task"
        now={BEFORE_BLOCK}
        highlightBlockId="b1"
      />,
    );

    const block = screen.getByRole("gridcell");
    expect(block.className).toMatch(/ring-accent-umber/);
    expect(block).toHaveAttribute("data-highlighted", "true");
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
  });

  it("does not highlight a different block", () => {
    render(
      <GridBlock
        block={makeBlock("planned")}
        type="task"
        now={BEFORE_BLOCK}
        highlightBlockId="another-block"
      />,
    );

    expect(screen.getByRole("gridcell").className).not.toMatch(
      /ring-accent-umber/,
    );
  });
});

describe("GridBlock editor dismissal", () => {
  it("closes the editor on a press elsewhere and a press on its own block toggles it shut", () => {
    renderBlock(makeBlock("planned"));
    const cell = screen.getByRole("gridcell");

    fireEvent.pointerDown(cell);
    fireEvent.click(cell);
    expect(
      screen.getByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();

    // A press the page swallows still closes it.
    const elsewhere = document.createElement("div");
    elsewhere.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      event.stopPropagation();
    });
    document.body.appendChild(elsewhere);
    fireEvent.pointerDown(elsewhere);
    expect(screen.queryByRole("dialog", { name: "Edit slot" })).toBeNull();
    elsewhere.remove();

    fireEvent.pointerDown(cell);
    fireEvent.click(cell);
    expect(
      screen.getByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();

    // Pressing the block that owns the open editor closes it and the click
    // that follows must not reopen it.
    fireEvent.pointerDown(cell);
    fireEvent.click(cell);
    expect(screen.queryByRole("dialog", { name: "Edit slot" })).toBeNull();
  });
});
