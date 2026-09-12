import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { SessionResolutionPage } from "../../pages/SessionResolutionPage";
import type { DayPlan } from "../../types/planner";

const mocks = vi.hoisted(() => ({
  useDayPlan: vi.fn(),
  markSessionDone: vi.fn(),
  markSessionMissed: vi.fn(),
  createSessionFeedback: vi.fn(),
}));

vi.mock("../../hooks/useDayPlan", () => ({
  useDayPlan: () => mocks.useDayPlan(),
}));

vi.mock("../../api/sessionFeedback", () => ({
  markSessionDone: (...args: unknown[]) => mocks.markSessionDone(...args),
  markSessionMissed: (...args: unknown[]) => mocks.markSessionMissed(...args),
  createSessionFeedback: (...args: unknown[]) =>
    mocks.createSessionFeedback(...args),
}));

function renderPage(
  initialEntry = "/planner/sessions/block-1?date=2026-07-03",
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <QueryClientProvider client={queryClient}>
        <Routes>
          <Route
            path="/planner/sessions/:blockId"
            element={<SessionResolutionPage />}
          />
        </Routes>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("SessionResolutionPage", () => {
  it("submits missed outcome, reason, and note", async () => {
    const dayPlan: DayPlan = {
      date: "2026-07-03",
      scheduled_blocks: [
        {
          id: "block-1",
          title: "Deep work",
          starts_at: "2026-07-03T09:00:00",
          ends_at: "2026-07-03T10:00:00",
          block_type: "focus",
          source: "manual",
          status: "planned",
          effort_category: "deep_work",
          life_area: "work",
          notes: null,
          tasks: [],
        },
      ],
      gcal_events: [],
      unscheduled_tasks: [],
      guidelines: [],
      digital_wellbeing: {
        segments: [],
        focus_block_compliance: [],
        focus_summary: {
          required_focus_minutes: null,
          today_focus_minutes: 0,
          in_block_distraction_minutes: 0,
          blocks: [],
        },
      },
    };

    mocks.useDayPlan.mockReturnValue({
      dayPlan,
      loading: false,
      error: null,
      refetch: vi.fn(),
    });
    mocks.markSessionMissed.mockResolvedValue({
      ...dayPlan.scheduled_blocks[0],
      status: "missed",
    });
    mocks.createSessionFeedback.mockResolvedValue({
      id: "feedback-1",
      time_block_id: "block-1",
      focus_rating: 2,
      work_rating: 2,
      note: "phone call",
      missed_reason: "interrupted",
      learning_id: null,
    });

    renderPage();

    expect(screen.getByText("Deep work")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /missed/i }));
    fireEvent.click(screen.getByRole("button", { name: /interrupted/i }));
    fireEvent.change(screen.getByPlaceholderText(/what happened/i), {
      target: { value: "Phone call" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() =>
      expect(mocks.markSessionMissed).toHaveBeenCalledWith("block-1"),
    );
    expect(mocks.createSessionFeedback).toHaveBeenCalledWith("block-1", {
      missed_reason: "interrupted",
      note: "Phone call",
    });
  });
});
