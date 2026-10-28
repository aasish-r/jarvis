import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  MonthlyReflectionPreview,
  WeeklySummaryPreview,
} from "../../types/journal";

const {
  getDailyReflection,
  getWeeklySummary,
  getMonthlyReflection,
  getMonthlyReflectionHistory,
  getWeeklySummaryHistory,
} = vi.hoisted(() => ({
  getDailyReflection: vi.fn(),
  getWeeklySummary: vi.fn(),
  getMonthlyReflection: vi.fn(),
  getMonthlyReflectionHistory: vi.fn<() => Promise<MonthlyReflectionPreview[]>>(
    async () => [],
  ),
  getWeeklySummaryHistory: vi.fn<() => Promise<WeeklySummaryPreview[]>>(
    async () => [],
  ),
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
  undoReceipt: vi.fn(),
  getDailyReflection,
  getWeeklySummary,
  getMonthlyReflection,
  getMonthlyReflectionHistory,
}));

vi.mock("../../api/weekly-summary", () => ({
  getHistory: getWeeklySummaryHistory,
}));

import { ToastProvider } from "../../ui";
import { Journal } from "../../pages/Journal";

function renderAt(route: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <MemoryRouter initialEntries={[route]}>
          <Journal />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function mockReflections({
  daily,
  weekly,
  monthly = null,
}: {
  daily: unknown;
  weekly: unknown;
  monthly?: unknown;
}) {
  getDailyReflection.mockResolvedValue(daily);
  getWeeklySummary.mockResolvedValue(weekly);
  getMonthlyReflection.mockResolvedValue(monthly);
}

describe("Journal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("keeps the editor before Sunday-first reflections", async () => {
    mockReflections({
      daily: {
        id: "daily-1",
        date: "2026-11-01",
        narrative: "Daily narrative",
        reflection_question: "Daily question",
        push_level_used: 2,
        generated_at: "2026-11-01T16:30:00Z",
      },
      weekly: {
        id: "weekly-1",
        week_start: "2026-10-26",
        narrative: "Weekly narrative",
        patterns: [],
        wins: [],
        reflection_question: "Weekly question",
        push_level_used: 2,
        generated_at: "2026-11-01T16:30:00Z",
        wellbeing_week: null,
      },
      monthly: {
        id: "monthly-1",
        month_start: "2026-10-01",
        narrative: "Monthly narrative",
        reflection_question: "Monthly question",
        push_level_used: 2,
        generated_at: "2026-11-01T16:30:00Z",
      },
    });

    renderAt("/journal?date=2026-11-01");

    const editor = await screen.findByRole("textbox");
    const daily = await screen.findByText("Your day");
    const weekly = await screen.findByText("Your week");
    const monthly = await screen.findByText("Your month");
    expect(
      editor.compareDocumentPosition(daily) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      daily.compareDocumentPosition(weekly) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      weekly.compareDocumentPosition(monthly) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(getWeeklySummary).toHaveBeenCalledWith("2026-10-26");
    expect(getMonthlyReflection).toHaveBeenCalledWith("2026-10-01");
  });

  it("shows no reflection chrome before a stored record exists", async () => {
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal?date=2026-08-03");

    await waitFor(() =>
      expect(screen.getByRole("textbox")).toBeInTheDocument(),
    );
    expect(screen.queryByText("Your day")).not.toBeInTheDocument();
    expect(screen.queryByText("Your week")).not.toBeInTheDocument();
    expect(getWeeklySummary).not.toHaveBeenCalled();
    expect(getMonthlyReflection).not.toHaveBeenCalled();
  });

  it("shows a stored daily reflection on a normal day", async () => {
    mockReflections({
      daily: {
        id: "daily-1",
        date: "2026-08-01",
        narrative: "Daily narrative",
        reflection_question: "Daily question",
        push_level_used: 2,
        generated_at: "2026-08-01T16:30:00Z",
      },
      weekly: null,
    });
    renderAt("/journal?date=2026-08-01");

    expect(await screen.findByText("Your day")).toBeInTheDocument();
    expect(getWeeklySummary).not.toHaveBeenCalled();
  });

  it("hides the weekly card when Sunday has no stored weekly reflection", async () => {
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal?date=2026-08-02");

    await screen.findByRole("textbox");
    expect(screen.queryByText("Your week")).not.toBeInTheDocument();
    expect(getWeeklySummary).toHaveBeenCalledWith("2026-07-27");
  });

  it("hides the monthly card when the first has no stored monthly reflection", async () => {
    mockReflections({ daily: null, weekly: null, monthly: null });
    renderAt("/journal?date=2026-08-01");

    await screen.findByRole("textbox");
    expect(screen.queryByText("Your month")).not.toBeInTheDocument();
    expect(getMonthlyReflection).toHaveBeenCalledWith("2026-07-01");
  });

  it("marks calendar dates from persisted reflection histories", async () => {
    mockReflections({ daily: null, weekly: null });
    getWeeklySummaryHistory.mockResolvedValue([
      {
        week_start: "2026-07-27",
        week_end: "2026-08-02",
        narrative_preview: "Weekly",
        generated_at: "2026-08-02T16:30:00Z",
      },
    ]);
    getMonthlyReflectionHistory.mockResolvedValue([
      { month_start: "2026-07-01", generated_at: "2026-08-01T16:30:00Z" },
    ]);
    renderAt("/journal?date=2026-08-03");

    await waitFor(() => {
      expect(
        screen.getByTestId("journal-calendar-date-2026-08-02"),
      ).toHaveAttribute("data-reflection", "weekly");
      expect(
        screen.getByTestId("journal-calendar-date-2026-08-01"),
      ).toHaveAttribute("data-reflection", "monthly");
    });
  });

  it("offers a small extraction recovery action only for a pending past entry", async () => {
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal?date=2026-08-01");

    expect(
      await screen.findByRole("button", { name: "Extract now" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Extract insights/i }),
    ).not.toBeInTheDocument();
  });

  it("reveals the rebuild button as soon as an extracted entry is edited", async () => {
    const { getEntry } = await import("../../api/journal");
    vi.mocked(getEntry).mockResolvedValueOnce({
      date: "2026-08-02",
      text: "My entry",
      extraction_status: "extracted",
      input_source_id: "entry-1",
      saved_at: "2026-08-02T10:00:00Z",
    });
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal");

    const editor = await screen.findByRole("textbox");
    expect(
      screen.queryByRole("button", { name: /Extract/i }),
    ).not.toBeInTheDocument();

    fireEvent.change(editor, { target: { value: "My entry, edited" } });

    expect(
      await screen.findByRole("button", { name: "Extract insights" }),
    ).toBeEnabled();
  });

  it("offers the manual rebuild for today's stale entry at any hour", async () => {
    const { getEntry } = await import("../../api/journal");
    vi.mocked(getEntry).mockResolvedValueOnce({
      date: "2026-08-02",
      text: "My entry",
      extraction_status: "stale",
      input_source_id: "entry-1",
      saved_at: "2026-08-02T10:00:00Z",
    });
    // Noon, well before the nightly run: the button is a rebuild, so it is
    // available at any hour.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-08-02T12:00:00Z"));
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal");

    const button = await screen.findByRole("button", {
      name: "Extract insights",
    });
    expect(button).toBeEnabled();
  });
});
