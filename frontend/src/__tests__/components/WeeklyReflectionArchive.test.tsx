import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { getByWeek, getHistory } = vi.hoisted(() => ({
  getByWeek: vi.fn(),
  getHistory: vi.fn(),
}));

vi.mock("../../api/weekly-summary", () => ({ getByWeek, getHistory }));

import { WeeklyReflectionArchive } from "../../components/WeeklyReflectionArchive";

const weeks = [
  { week_start: "2026-07-27", week_end: "2026-08-02", narrative_preview: "Latest week", generated_at: "2026-08-02T12:00:00Z" },
  { week_start: "2026-07-20", week_end: "2026-07-26", narrative_preview: "Middle week", generated_at: "2026-07-26T12:00:00Z" },
  { week_start: "2026-07-13", week_end: "2026-07-19", narrative_preview: "Older week", generated_at: "2026-07-19T12:00:00Z" },
];

function renderArchive() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><WeeklyReflectionArchive /></QueryClientProvider>);
}

describe("WeeklyReflectionArchive", () => {
  it("shows two recent weeks and one selected older full reflection", async () => {
    getHistory.mockResolvedValue(weeks);
    getByWeek.mockResolvedValue({
      id: "weekly-1", ...weeks[2], narrative: "A fuller older reflection.", patterns: [], wins: [], promises: [],
      reflection_question: "What next?", push_level_used: 1, wellbeing_week: null,
    });

    renderArchive();

    expect(await screen.findAllByRole("button", { name: /Jul/i })).toHaveLength(2);
    fireEvent.change(screen.getByLabelText("Older weekly reflection"), { target: { value: weeks[2].week_start } });
    expect(await screen.findByText("A fuller older reflection.")).toBeInTheDocument();
  });
});
