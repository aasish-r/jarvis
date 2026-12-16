import { DndContext } from "@dnd-kit/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { TimeGrid } from "../../components/TimeGrid";
import type { TaskSummaryOut, TimeBlockOut } from "../../types/planner";

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

const task: TaskSummaryOut = {
  id: "task-1",
  title: "Write launch notes",
  priority: 2,
  goal_id: null,
  due_date: null,
  effort_category: "deep_work",
  estimated_minutes: 45,
  completed_at: null,
  life_area: "work",
};

vi.mock("../../hooks/useOpenTasks", () => ({
  useOpenTasks: () => ({ tasks: [task], loading: false, error: null }),
}));

describe("TimeGrid manual slot creation", () => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  it("creates a focus slot from an empty grid row with a linked task", () => {
    const onCreateSlot = vi.fn();

    render(
      <QueryClientProvider client={queryClient}>
        <DndContext>
          <TimeGrid
            scheduledBlocks={[]}
            gcalEvents={[]}
            selectedDate="2026-05-28"
            onCreateSlot={onCreateSlot}
          />
        </DndContext>
      </QueryClientProvider>,
    );

    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerEnter(screen.getByLabelText("10:00 to 10:30"));
    fireEvent.pointerUp(screen.getByLabelText("10:00 to 10:30"));
    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Morning focus" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Work" }));
    fireEvent.click(screen.getByRole("button", { name: /Write launch notes/ }));
    fireEvent.click(screen.getByRole("button", { name: "Create slot" }));

    expect(onCreateSlot).toHaveBeenCalledWith({
      block_type: "focus",
      source: "manual",
      title: "Morning focus",
      starts_at: "2026-05-28T09:00:00",
      ends_at: "2026-05-28T10:30:00",
      life_area: "work",
      goal_id: null,
      task_ids: ["task-1"],
      effort_category: "deep_work",
    });
  });

  it("closes the create form on a press anywhere else, even one the page cancels", () => {
    render(
      <QueryClientProvider client={queryClient}>
        <DndContext>
          <TimeGrid
            scheduledBlocks={[]}
            gcalEvents={[]}
            selectedDate="2026-05-28"
            onCreateSlot={vi.fn()}
          />
        </DndContext>
      </QueryClientProvider>,
    );
    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerEnter(screen.getByLabelText("10:00 to 10:30"));
    fireEvent.pointerUp(screen.getByLabelText("10:00 to 10:30"));
    expect(screen.getByLabelText("Slot title")).toBeInTheDocument();

    const elsewhere = document.createElement("div");
    elsewhere.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      event.stopPropagation();
    });
    document.body.appendChild(elsewhere);
    fireEvent.pointerDown(elsewhere);

    expect(screen.queryByLabelText("Slot title")).toBeNull();
    elsewhere.remove();
  });

  it("does not open the create form on a plain click", () => {
    const onCreateSlot = vi.fn();

    render(
      <QueryClientProvider client={queryClient}>
        <DndContext>
          <TimeGrid
            scheduledBlocks={[]}
            gcalEvents={[]}
            selectedDate="2026-05-28"
            onCreateSlot={onCreateSlot}
          />
        </DndContext>
      </QueryClientProvider>,
    );

    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerUp(screen.getByLabelText("09:00 to 09:30"));

    expect(onCreateSlot).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Slot title")).not.toBeInTheDocument();
  });

  it("shows the block type tag for manual meeting slots", () => {
    const meetingBlock: TimeBlockOut = {
      id: "slot-1",
      title: "Dinner",
      starts_at: "2026-05-28T18:00:00",
      ends_at: "2026-05-28T18:30:00",
      block_type: "meeting",
      source: "manual",
      status: "planned",
      life_area: "personal",
      effort_category: null,
      notes: "Dinner",
      tasks: [],
    };

    render(
      <QueryClientProvider client={queryClient}>
        <DndContext>
          <TimeGrid
            scheduledBlocks={[meetingBlock]}
            gcalEvents={[]}
            selectedDate="2026-05-28"
          />
        </DndContext>
      </QueryClientProvider>,
    );

    expect(screen.getByText("Meeting")).toBeInTheDocument();
    expect(screen.getByText("Personal")).toBeInTheDocument();
  });

  it("lets the user nudge the start/end times before saving", () => {
    const onCreateSlot = vi.fn();

    render(
      <QueryClientProvider client={queryClient}>
        <DndContext>
          <TimeGrid
            scheduledBlocks={[]}
            gcalEvents={[]}
            selectedDate="2026-05-28"
            onCreateSlot={onCreateSlot}
          />
        </DndContext>
      </QueryClientProvider>,
    );

    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerEnter(screen.getByLabelText("09:30 to 10:00"));
    fireEvent.pointerUp(screen.getByLabelText("09:30 to 10:00"));

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Deep work" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "09:15" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "10:45" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create slot" }));

    expect(onCreateSlot).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Deep work",
        starts_at: "2026-05-28T09:15:00",
        ends_at: "2026-05-28T10:45:00",
      }),
    );
  });

  it("blocks creation when end time is not after start time", () => {
    const onCreateSlot = vi.fn();

    render(
      <QueryClientProvider client={queryClient}>
        <DndContext>
          <TimeGrid
            scheduledBlocks={[]}
            gcalEvents={[]}
            selectedDate="2026-05-28"
            onCreateSlot={onCreateSlot}
          />
        </DndContext>
      </QueryClientProvider>,
    );

    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerEnter(screen.getByLabelText("09:30 to 10:00"));
    fireEvent.pointerUp(screen.getByLabelText("09:30 to 10:00"));

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Bad slot" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "08:00" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create slot" }));

    expect(
      screen.getByText("End time must be after start time."),
    ).toBeInTheDocument();
    expect(onCreateSlot).not.toHaveBeenCalled();
  });
});
