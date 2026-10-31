// @vitest-environment jsdom
// happy-dom resolves `100vh` in calc() to a pixel value, so the max-height
// assertion below needs jsdom's pass-through of the raw calc expression.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SlotEditor } from "../../components/SlotEditor";
import type { TimeBlockOut } from "../../types/planner";

const { cancelSlotMock } = vi.hoisted(() => ({
  cancelSlotMock: vi.fn(async () => ({})),
}));

vi.mock("../../api/planner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/planner")>();
  return { ...actual, cancelSlot: cancelSlotMock };
});

function makeBlock(overrides: Partial<TimeBlockOut> = {}): TimeBlockOut {
  return {
    id: "slot-1",
    title: "Morning focus",
    starts_at: "2026-05-28T09:00:00",
    ends_at: "2026-05-28T10:00:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    life_area: "personal",
    effort_category: null,
    notes: null,
    tasks: [],
    ...overrides,
  };
}

function renderEditor(
  block: TimeBlockOut = makeBlock(),
  tasks: TimeBlockOut["tasks"] = [],
) {
  const onUpdate = vi.fn();
  const onClose = vi.fn();
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <SlotEditor
        block={block}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={tasks}
        onUpdate={onUpdate}
        onClose={onClose}
      />
    </QueryClientProvider>,
  );
  return { ...view, onUpdate, onClose };
}

describe("SlotEditor", () => {
  beforeEach(() => {
    cancelSlotMock.mockReset();
    cancelSlotMock.mockResolvedValue({});
  });

  it("caps the editor height based on its anchor position", () => {
    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByRole("dialog", { name: "Edit slot" })).toHaveStyle(
      "max-height: calc(1rem + 100vh - 10px)",
    );
  });

  it("saves title, time, and block type changes", () => {
    const onUpdate = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={onUpdate}
        onClose={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Planner polish" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "09:30" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "10:30" },
    });
    fireEvent.change(screen.getByLabelText("Slot type"), {
      target: { value: "meeting" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Work" }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith("slot-1", {
      title: "Planner polish",
      starts_at: "2026-05-28T09:30:00",
      ends_at: "2026-05-28T10:30:00",
      block_type: "meeting",
      life_area: "work",
      goal_id: null,
      task_ids: [],
      effort_category: null,
    });
  });

  it("requires a title before saving", () => {
    const onUpdate = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={onUpdate}
        onClose={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: " " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(
      screen.getByText("Name this slot before saving."),
    ).toBeInTheDocument();
    expect(onUpdate).not.toHaveBeenCalled();
  });

  it("opens the compact cancel popover from its cancel control and writes on commit", async () => {
    const { onClose } = renderEditor();

    fireEvent.click(screen.getByRole("button", { name: "Cancel slot" }));

    expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();
    expect(cancelSlotMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(cancelSlotMock).toHaveBeenCalledWith("slot-1", {
        reason: undefined,
        scope: "this",
      }),
    );
    // A committed cancel closes the editor along with the popover.
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("writes nothing when the cancel popover is dismissed", () => {
    renderEditor();

    fireEvent.click(screen.getByRole("button", { name: "Cancel slot" }));
    expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();

    fireEvent.mouseDown(document.body);

    expect(cancelSlotMock).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cancel-popover")).not.toBeInTheDocument();
    // The editor stays open: only the popover was dismissed.
    expect(
      screen.getByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();
  });

  it("writes nothing when Escape dismisses the cancel popover", () => {
    renderEditor();

    fireEvent.click(screen.getByRole("button", { name: "Cancel slot" }));
    fireEvent.keyDown(document, { key: "Escape" });

    expect(cancelSlotMock).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cancel-popover")).not.toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();
  });

  it("preselects linked tasks as chips and keeps existing on save", () => {
    const onUpdate = vi.fn();
    const linkedTask = {
      id: "task-9",
      title: "Refactor slots",
      priority: 2,
      effort_category: "deep_work" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 30,
      completed_at: null,
    };

    render(
      <SlotEditor
        block={makeBlock({ tasks: [linkedTask] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[linkedTask]}
        onUpdate={onUpdate}
        onClose={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Unlink Refactor slots" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({ task_ids: ["task-9"] }),
    );
  });

  it("derives effort_category from the first selected task", () => {
    const onUpdate = vi.fn();
    const newTask = {
      id: "task-42",
      title: "Run errands",
      priority: 3,
      effort_category: "errand" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 20,
      completed_at: null,
    };

    render(
      <SlotEditor
        block={makeBlock({ block_type: "focus", tasks: [] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[newTask]}
        onUpdate={onUpdate}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Run errands/ }));
    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Errands" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({
        task_ids: ["task-42"],
        effort_category: "errand",
      }),
    );
  });

  it("warns when linked tasks have mixed life areas", () => {
    const workTask = {
      id: "task-1",
      title: "Work task",
      priority: 1,
      effort_category: "deep_work" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 30,
      completed_at: null,
      life_area: "work" as const,
    };
    const personalTask = {
      id: "task-2",
      title: "Personal task",
      priority: 2,
      effort_category: "errand" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 20,
      completed_at: null,
      life_area: "personal" as const,
    };

    render(
      <SlotEditor
        block={makeBlock({ tasks: [workTask] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[workTask, personalTask]}
        onUpdate={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Personal task/ }));

    expect(
      screen.getByText(
        "Linked tasks include both work and personal. This block is marked Personal.",
      ),
    ).toBeInTheDocument();
  });
});

describe("SlotEditor on a running session", () => {
  const running = () =>
    makeBlock({
      title: "Focus session",
      status: "in_progress",
      ends_at: null,
    });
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

  it("renders the content-only editor", () => {
    renderEditor(running(), [candidate]);

    expect(
      screen.getByRole("dialog", { name: "Focus session" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Started 09:00 · running")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Link the tasks you're working on. The timer keeps running.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Search tasks")).toBeInTheDocument();
    // The clock, slot type, repeat and cancel controls stay out of reach.
    expect(screen.queryByLabelText("Slot title")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Start time")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("End time")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Slot type")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Cancel slot" }),
    ).not.toBeInTheDocument();
  });

  it("saves only the task set", async () => {
    const { onUpdate, onClose } = renderEditor(running(), [candidate]);

    fireEvent.click(screen.getByRole("button", { name: /Trip planning/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith("slot-1", {
      task_ids: ["task-1"],
    });
    // The submit handler awaits the write before closing.
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("shows the session's existing tasks and can unlink them", () => {
    const linked = candidate;
    const block = running();
    block.tasks = [linked];
    const { onUpdate } = renderEditor(block, [linked]);

    expect(
      screen.getByRole("button", { name: "Unlink Trip planning" }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Unlink Trip planning" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith("slot-1", { task_ids: [] });
  });
});
