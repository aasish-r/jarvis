import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/mental", () => ({
  getMentalFocusOverview: vi.fn(async () => ({
    date: "2026-06-27",
    focus_summary: {
      required_focus_minutes: 240,
      today_focus_minutes: 200,
      in_block_distraction_minutes: 19,
      blocks: [
        {
          status: "distracted",
          distraction_minutes: 19,
        },
      ],
    },
    day_distractions: {
      minutes: 37,
      opens: 18,
      sources: [{ label: "x.com", opens: 18, active_minutes: 37 }],
      segments: [],
      by_hour: [],
    },
    rules: [
      {
        id: "g1",
        text: "Focus for 4 hours daily",
        status: "behind",
        detail: "40m remaining",
      },
    ],
    habits: [
      {
        id: "habit-1",
        title: "10m meditation",
        done: false,
        source: null,
        evidence: null,
      },
    ],
    progress: {
      days: [],
      follow_through: { done: 0, missed: 0, rate: 0 },
      top_ruptures: [],
      plan_vs_reality: { planned_min: 240, focused_min: 200, note: null },
      has_history: false,
    },
  })),
  completeFocusHabit: vi.fn(async () => undefined),
  deleteFocusHabitCompletion: vi.fn(async () => undefined),
  createFocusHabit: vi.fn(async () => undefined),
  patchFocusHabit: vi.fn(async () => undefined),
  deleteFocusHabit: vi.fn(async () => undefined),
}));

import { completeFocusHabit, createFocusHabit } from "../../api/mental";
import { MentalFocusDashboard } from "../../components/MentalFocusDashboard";

function wrap() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <MemoryRouter>
      <QueryClientProvider client={qc}>
        <MentalFocusDashboard date="2026-06-27" />
      </QueryClientProvider>
    </MemoryRouter>
  );
}

describe("MentalFocusDashboard", () => {
  it("renders focus evidence and toggles habits", async () => {
    render(wrap());

    expect(await screen.findByText("Focus today")).toBeInTheDocument();
    expect(screen.getAllByText("3h 20m").length).toBeGreaterThan(0);
    expect(screen.getByText(/19m distracted/i)).toBeInTheDocument();
    expect(screen.getByText("x.com")).toBeInTheDocument();
    expect(screen.queryByText("Coaching")).not.toBeInTheDocument();
    expect(screen.queryByText(/grounded coaching/i)).not.toBeInTheDocument();
    expect(screen.getByText("Progress")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /manage rules/i })).toHaveAttribute(
      "href",
      "/settings/memory",
    );

    fireEvent.click(screen.getByRole("checkbox", { name: /10m meditation/i }));

    await waitFor(() => {
      expect(completeFocusHabit).toHaveBeenCalledWith("habit-1", "2026-06-27");
    });

    fireEvent.click(screen.getByRole("button", { name: /manage/i }));
    fireEvent.change(screen.getByPlaceholderText(/habit title/i), {
      target: { value: "Phone away" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));

    await waitFor(() => {
      expect(createFocusHabit).toHaveBeenCalledWith({
        title: "Phone away",
      });
    });
  });
});
