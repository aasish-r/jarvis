import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render as rtlRender,
  screen,
} from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GridBlock } from "../../components/GridBlock";
import { PlannerHeader } from "../../components/PlannerHeader";
import type { TimeBlockOut } from "../../types/planner";

// The slot editor's Delete is a mutation, so every mount sits under a client.
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
});
function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}
function render(ui: ReactElement) {
  return rtlRender(ui, { wrapper: Providers });
}

const { toastMock } = vi.hoisted(() => ({ toastMock: vi.fn() }));
vi.mock("../../ui/useToast", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../ui/useToast")>();
  return { ...actual, useToast: () => toastMock };
});

vi.mock("@dnd-kit/core", () => ({
  useDraggable: () => ({
    attributes: {},
    listeners: {},
    setNodeRef: vi.fn(),
    transform: null,
    isDragging: false,
  }),
}));

function runningBlock(): TimeBlockOut {
  return {
    id: "focus-1",
    title: "Focus session",
    starts_at: "2026-09-05T09:00:00Z",
    ends_at: null,
    block_type: "focus",
    source: "manual",
    status: "in_progress",
    life_area: "personal",
    effort_category: null,
    notes: null,
    tasks: [],
  } as unknown as TimeBlockOut;
}

function completedBlock(): TimeBlockOut {
  return {
    ...runningBlock(),
    ends_at: "2026-09-05T09:30:00Z",
    status: "done",
  } as TimeBlockOut;
}

describe("focus sessions", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-09-05T09:01:00Z"));
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      value: vi.fn().mockReturnValue({ matches: false }),
    });
  });

  it("starts focus once and hides the action while a session is running", () => {
    const onStartFocus = vi.fn();
    const { rerender } = render(
      (
        <PlannerHeader
          selectedDate="2026-09-05"
          onSelectDate={vi.fn()}
          onStartFocus={onStartFocus}
        />
      ) as unknown as React.ReactElement,
    );

    fireEvent.click(screen.getByRole("button", { name: "Start focus" }));
    expect(onStartFocus).toHaveBeenCalledTimes(1);

    rerender(
      (
        <PlannerHeader
          selectedDate="2026-09-05"
          onSelectDate={vi.fn()}
          onStartFocus={onStartFocus}
          hasRunningFocus
        />
      ) as unknown as React.ReactElement,
    );

    expect(screen.queryByRole("button", { name: "Start focus" })).toBeNull();
  });

  it("keeps the planner header free of a second Finish while focus is running", () => {
    render(
      (
        <PlannerHeader
          selectedDate="2026-09-05"
          onSelectDate={vi.fn()}
          hasRunningFocus
        />
      ) as unknown as React.ReactElement,
    );

    // The running session's one Finish is the top bar chip; the page body
    // shows no strip and offers no Start while one runs.
    expect(screen.queryByRole("button", { name: /end focus/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /finish/i })).toBeNull();
    expect(screen.queryByRole("button", { name: "Start focus" })).toBeNull();
  });

  it("renders a recovered running session through the current time", () => {
    render(
      (
        <GridBlock
          block={runningBlock()}
          type="task"
          now={new Date("2026-09-05T09:01:00Z")}
        />
      ) as unknown as React.ReactElement,
    );

    expect(screen.getByText("Focus session")).toBeInTheDocument();
    expect(screen.getByText("01:00")).toBeInTheDocument();
    // A running block has no delete control: Finish owns it.
    expect(
      screen.queryByRole("button", { name: "Cancel slot" }),
    ).not.toBeInTheDocument();
  });

  it("links tasks to the running session without ending it", () => {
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

    render(
      (
        <GridBlock
          block={runningBlock()}
          type="task"
          tasks={[candidate]}
          onUpdate={onUpdate}
          now={new Date("2026-09-05T09:01:00Z")}
        />
      ) as unknown as React.ReactElement,
    );

    fireEvent.click(screen.getByRole("gridcell"));
    expect(
      screen.getByRole("dialog", { name: "Focus session" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Trip planning/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    // One content write; the timer keeps running and Finish stays the only
    // thing that can write the session's end.
    expect(onUpdate).toHaveBeenCalledWith("focus-1", { task_ids: ["task-1"] });
    expect(screen.getByText("01:00")).toBeInTheDocument();
  });
  it("updates elapsed time locally without a request callback", () => {
    const { rerender } = render(
      (
        <GridBlock
          block={runningBlock()}
          type="task"
          now={new Date("2026-09-05T09:01:00Z")}
        />
      ) as unknown as React.ReactElement,
    );

    act(() => vi.advanceTimersByTime(60_000));
    rerender(
      (
        <GridBlock
          block={runningBlock()}
          type="task"
          now={new Date("2026-09-05T09:02:00Z")}
        />
      ) as unknown as React.ReactElement,
    );

    expect(screen.getByText("02:00")).toBeInTheDocument();
  });

  it("keeps finished details open when their save rejects", async () => {
    const onUpdate = vi.fn().mockRejectedValue(new Error("offline"));
    const onFinishedEditorClosed = vi.fn();

    render(
      (
        <GridBlock
          block={completedBlock()}
          type="task"
          openEditor
          onUpdate={onUpdate}
          onFinishedEditorClosed={onFinishedEditorClosed}
        />
      ) as unknown as React.ReactElement,
    );

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await act(async () => {});

    expect(
      screen.getByText("Couldn't save slot. Try again."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Focus check-in" })).toBeNull();
    expect(onFinishedEditorClosed).not.toHaveBeenCalled();
  });

  it("gives an immediately finished session a valid default end time", () => {
    render(
      (
        <GridBlock
          block={{ ...completedBlock(), ends_at: "2026-09-05T09:00:30Z" }}
          type="task"
          openEditor
        />
      ) as unknown as React.ReactElement,
    );

    expect(screen.getByLabelText("End time")).toHaveValue("09:01");
  });
});

describe("planner header on another day", () => {
  it("offers one way back to today", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-09-05T12:00:00Z"));
    const onSelectDate = vi.fn();
    render(
      (
        <PlannerHeader selectedDate="2026-09-02" onSelectDate={onSelectDate} />
      ) as unknown as React.ReactElement,
    );

    const back = screen.getAllByRole("button", { name: /Back to today/ });
    expect(back).toHaveLength(1);
    fireEvent.click(back[0]);
    expect(onSelectDate).toHaveBeenCalledWith("2026-09-05");
    vi.useRealTimers();
  });
});
