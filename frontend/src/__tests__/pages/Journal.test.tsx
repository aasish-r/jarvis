import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { getDailyReflection, getWeeklySummary } = vi.hoisted(() => ({
  getDailyReflection: vi.fn(),
  getWeeklySummary: vi.fn(),
}));

vi.mock("../../api/journal", () => ({
  getEntry: vi.fn(async (date: string) => ({
    date,
    text: "My entry",
    extraction_status: "pending",
    input_source_id: "entry-1",
    saved_at: "2026-08-02T10:00:00Z",
  })),
  listEntryDates: vi.fn(async () => []),
  saveEntry: vi.fn(),
  extractEntry: vi.fn(),
  getDailyReflection,
  getWeeklySummary,
}));

import { Journal } from "../../pages/Journal";

function renderAt(route: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[route]}>
        <Journal />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function mockReflections({ daily, weekly }: { daily: unknown; weekly: unknown }) {
  getDailyReflection.mockResolvedValue(daily);
  getWeeklySummary.mockResolvedValue(weekly);
}

describe("Journal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("keeps the editor before Sunday reflections", async () => {
    mockReflections({
      daily: {
        id: "daily-1", date: "2026-08-02", narrative: "Daily narrative",
        reflection_question: "Daily question", push_level_used: 2, generated_at: "2026-08-02T16:30:00Z",
      },
      weekly: {
        id: "weekly-1", week_start: "2026-07-27", narrative: "Weekly narrative",
        patterns: [], wins: [], promises: [], reflection_question: "Weekly question",
        push_level_used: 2, generated_at: "2026-08-02T16:30:00Z", wellbeing_week: null,
      },
    });

    renderAt("/journal?date=2026-08-02");

    const editor = await screen.findByRole("textbox");
    const daily = await screen.findByText("Your day");
    const weekly = await screen.findByText("Your week");
    expect(editor.compareDocumentPosition(daily) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(daily.compareDocumentPosition(weekly) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(getWeeklySummary).toHaveBeenCalledWith("2026-07-27");
  });

  it("shows no reflection chrome before a stored record exists", async () => {
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal?date=2026-08-01");

    await waitFor(() => expect(screen.getByRole("textbox")).toBeInTheDocument());
    expect(screen.queryByText("Your day")).not.toBeInTheDocument();
    expect(screen.queryByText("Your week")).not.toBeInTheDocument();
    expect(getWeeklySummary).not.toHaveBeenCalled();
  });
});
