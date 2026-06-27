import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/mental", () => ({
  getMentalFocusDashboard: vi.fn(async () => ({
    date: "2026-06-27",
    stats: {
      planned_focus_minutes: 240,
      actual_focus_minutes: 200,
      quality_score: 4.1,
      distraction_opens: 24,
      slipped_minutes: 52,
    },
    blocks: [
      {
        id: "block-1",
        start_time: "09:00",
        end_time: "10:30",
        title: "Deep work: Planner polish",
        planned_minutes: 90,
        focused_minutes: 71,
        slipped_minutes: 19,
        opens: 7,
        top_distraction: "x.com",
      },
    ],
    top_distractions: [
      {
        label: "x.com",
        opens: 18,
        active_minutes: 37,
        context: "mostly during 09:00 block",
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
    <QueryClientProvider client={qc}>
      <MentalFocusDashboard date="2026-06-27" />
    </QueryClientProvider>
  );
}

describe("MentalFocusDashboard", () => {
  it("renders dashboard stats, blocks, distractions, and toggles habits", async () => {
    render(wrap());

    expect(await screen.findByText("Focus time")).toBeInTheDocument();
    expect(screen.getByText("3h 20m")).toBeInTheDocument();
    expect(screen.getByText("Deep work: Planner polish")).toBeInTheDocument();
    expect(screen.getByText(/19m slipped/i)).toBeInTheDocument();
    expect(screen.getByText("x.com")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("checkbox", { name: /10m meditation/i }));

    await waitFor(() => {
      expect(completeFocusHabit).toHaveBeenCalledWith("habit-1", "2026-06-27");
    });

    fireEvent.click(screen.getByRole("button", { name: /manage/i }));
    fireEvent.change(screen.getByPlaceholderText(/habit title/i), {
      target: { value: "Phone away" },
    });
    fireEvent.change(screen.getByPlaceholderText(/keywords/i), {
      target: { value: "phone away, kept my phone away" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));

    await waitFor(() => {
      expect(createFocusHabit).toHaveBeenCalledWith({
        title: "Phone away",
        match_keywords: ["phone away", "kept my phone away"],
        active: true,
      });
    });
  });
});
