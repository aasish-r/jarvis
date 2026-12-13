import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useContext } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RunningFocusChip } from "../components/RunningFocusChip";
import {
  SlotFollowUpContext,
  useSlotFollowUpState,
} from "../hooks/useSlotFollowUp";
import type { TimeBlockOut } from "../types/planner";
import { ToastProvider } from "../ui";
import { ViewActionsProvider } from "../viewComponents/ViewActionsContext";
import "../viewComponents";

const day = vi.hoisted(() => ({ blocks: [] as unknown[] }));

vi.mock("../hooks/useDayPlan", () => ({
  useDayPlan: () => ({
    dayPlan: { date: "today", scheduled_blocks: day.blocks },
    loading: false,
    error: null,
    refetch: vi.fn(),
  }),
}));

function block(over: Partial<TimeBlockOut> = {}): TimeBlockOut {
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
    ...over,
  } as unknown as TimeBlockOut;
}

function Probe() {
  const location = useLocation();
  const followUp = useContext(SlotFollowUpContext);
  return (
    <>
      <span data-testid="path">{location.pathname}</span>
      <span data-testid="finished">{followUp?.finishedBlockId ?? ""}</span>
    </>
  );
}

function Shell({
  invokeAction,
}: {
  invokeAction: (...args: unknown[]) => Promise<unknown>;
}) {
  const followUp = useSlotFollowUpState();
  return (
    <SlotFollowUpContext.Provider value={followUp}>
      <ViewActionsProvider
        value={{
          approvePending: vi.fn(),
          rejectPending: vi.fn(),
          undoAction: vi.fn(),
          invokeAction: invokeAction as never,
        }}
      >
        <RunningFocusChip />
        <Probe />
      </ViewActionsProvider>
    </SlotFollowUpContext.Provider>
  );
}

function renderChip(
  invokeAction: (...args: unknown[]) => Promise<unknown> = vi.fn(async () => ({
    status: "executed",
    views: [],
  })),
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={["/journal"]}>
          <Shell invokeAction={invokeAction} />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return invokeAction;
}

describe("RunningFocusChip", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date("2026-09-05T09:42:00Z"));
    day.blocks = [];
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows nothing when no focus session runs", () => {
    day.blocks = [block({ status: "done", ends_at: "2026-09-05T09:30:00Z" })];
    renderChip();

    expect(screen.queryByTestId("running-focus-chip")).not.toBeInTheDocument();
  });

  it("ignores a running block that is not a focus session", () => {
    day.blocks = [block({ block_type: "meeting" })];
    renderChip();

    expect(screen.queryByTestId("running-focus-chip")).not.toBeInTheDocument();
  });

  it("shows Focusing with the elapsed time, counting up", () => {
    day.blocks = [block()];
    renderChip();

    expect(screen.getByTestId("running-focus-chip")).toHaveTextContent(
      "Focusing",
    );
    expect(screen.getByTestId("running-focus-timer")).toHaveTextContent(
      "42:00",
    );
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.getByTestId("running-focus-timer")).toHaveTextContent(
      "42:05",
    );
  });

  it("ends the session through finish_focus, then hands the block to the finished-slot editor on the Planner", async () => {
    day.blocks = [block()];
    const invokeAction = renderChip();

    fireEvent.click(screen.getByRole("button", { name: "Finish" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.dayCalendar",
        "finish_focus",
        { block_id: "focus-1" },
      ),
    );
    await waitFor(() =>
      expect(screen.getByTestId("path")).toHaveTextContent("/planner"),
    );
    expect(screen.getByTestId("finished")).toHaveTextContent("focus-1");
  });

  it("says it couldn't end the session, keeps the chip and does not leave the page", async () => {
    day.blocks = [block()];
    renderChip(vi.fn(async () => Promise.reject(new Error("boom"))));

    fireEvent.click(screen.getByRole("button", { name: "Finish" }));

    expect(
      await screen.findByText("Couldn't end the focus session. Try again."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("running-focus-chip")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Finish" })).toBeEnabled();
    expect(screen.getByTestId("path")).toHaveTextContent("/journal");
    expect(screen.getByTestId("finished")).toHaveTextContent("");
  });
});
