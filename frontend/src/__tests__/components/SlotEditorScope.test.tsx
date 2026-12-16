import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SlotEditor } from "../../components/SlotEditor";
import type {
  RecurrenceInput,
  TaskSummaryOut,
  TimeBlockOut,
} from "../../types/planner";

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

const weekly: RecurrenceInput = {
  freq: "weekly",
  interval: 1,
  weekdays: [0, 2, 4],
  month_day: null,
  until: null,
  count: null,
};

function makeBlock(overrides: Partial<TimeBlockOut> = {}): TimeBlockOut {
  return {
    id: "slot-1",
    title: "Morning writing",
    starts_at: "2026-09-21T09:00:00",
    ends_at: "2026-09-21T10:00:00",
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

function makeTask(overrides: Partial<TaskSummaryOut> = {}): TaskSummaryOut {
  return {
    id: "task-1",
    title: "Write intro",
    priority: 2,
    effort_category: null,
    goal_id: null,
    life_area: "personal",
    due_date: null,
    estimated_minutes: null,
    completed_at: null,
    ...overrides,
  };
}

function renderEditor(block: TimeBlockOut, tasks: TaskSummaryOut[] = []) {
  const onUpdate = vi.fn();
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
        onClose={vi.fn()}
      />
    </QueryClientProvider>,
  );
  return { ...view, onUpdate };
}

describe("SlotEditor recurrence scope flow", () => {
  it("asks which slots before saving a series occurrence", async () => {
    const { onUpdate } = renderEditor(
      makeBlock({ series_id: "series-1", recurrence: weekly }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.getByTestId("scope-option-this")).toBeInTheDocument();
    expect(onUpdate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("scope-option-all"));

    await waitFor(() =>
      expect(onUpdate).toHaveBeenCalledWith(
        "slot-1",
        expect.objectContaining({ scope: "all", recurrence: weekly }),
      ),
    );
  });

  it("does not ask for a standalone slot", () => {
    const { onUpdate } = renderEditor(makeBlock());

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.queryByTestId("scope-option-this")).not.toBeInTheDocument();
    expect(onUpdate).toHaveBeenCalledTimes(1);
    expect(onUpdate.mock.calls[0][1]).not.toHaveProperty("scope");
  });

  it("offers the recurrence scope in the cancel popover, defaulting to this slot", async () => {
    cancelSlotMock.mockReset();
    cancelSlotMock.mockResolvedValue({});
    renderEditor(makeBlock({ series_id: "series-1", recurrence: weekly }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel slot" }));

    expect(screen.getByTestId("cancel-scope-this")).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByTestId("cancel-scope-following"));
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(cancelSlotMock).toHaveBeenCalledWith("slot-1", {
        reason: undefined,
        scope: "following",
      }),
    );
  });

  it("hides the scope choice for a standalone slot", () => {
    renderEditor(makeBlock());

    fireEvent.click(screen.getByRole("button", { name: "Cancel slot" }));

    expect(screen.queryByTestId("cancel-scope-this")).not.toBeInTheDocument();
  });
});

describe("SlotEditor task content on a recurring occurrence", () => {
  it("shows the task picker for an existing series occurrence", () => {
    renderEditor(makeBlock({ series_id: "series-1", recurrence: weekly }));

    expect(screen.getByLabelText("Search tasks")).toBeInTheDocument();
    expect(screen.queryByText(/can't link tasks/i)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/can't be linked to a repeating slot/i),
    ).not.toBeInTheDocument();
  });

  it("keeps the repeat control usable when the occurrence has tasks", () => {
    const task = makeTask();
    renderEditor(
      makeBlock({
        series_id: "series-1",
        recurrence: weekly,
        tasks: [task],
      }),
      [task],
    );

    expect(screen.getByRole("button", { name: "Repeat" })).toBeInTheDocument();
    expect(
      screen.queryByText(/Unlink tasks to add a repeat/i),
    ).not.toBeInTheDocument();
  });

  it("saves a task-only change through the plain update, keeping the series", async () => {
    const task = makeTask();
    const { onUpdate } = renderEditor(
      makeBlock({ series_id: "series-1", recurrence: weekly }),
      [task],
    );

    fireEvent.click(screen.getByRole("button", { name: task.title }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(onUpdate).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId("scope-option-this")).not.toBeInTheDocument();

    const [id, payload] = onUpdate.mock.calls[0];
    expect(id).toBe("slot-1");
    expect(payload.task_ids).toEqual([task.id]);
    expect(payload).not.toHaveProperty("recurrence");
    expect(payload).not.toHaveProperty("scope");
    expect(payload).not.toHaveProperty("clear_recurrence");
    expect(payload).not.toHaveProperty("occurrence_date");
  });

  it("saves unlinking the occurrence's tasks without a scope question", async () => {
    const task = makeTask();
    const { onUpdate } = renderEditor(
      makeBlock({
        series_id: "series-1",
        recurrence: weekly,
        tasks: [task],
      }),
      [task],
    );

    fireEvent.click(
      screen.getByRole("button", { name: `Unlink ${task.title}` }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(onUpdate).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId("scope-option-this")).not.toBeInTheDocument();
    expect(onUpdate.mock.calls[0][1]).toEqual({
      title: "Morning writing",
      task_ids: [],
    });
  });

  it("still asks for a scope when the occurrence's own fields change", async () => {
    const { onUpdate } = renderEditor(
      makeBlock({ series_id: "series-1", recurrence: weekly }),
    );

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Renamed occurrence" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.getByTestId("scope-option-this")).toBeInTheDocument();
    expect(onUpdate).not.toHaveBeenCalled();
  });
});
