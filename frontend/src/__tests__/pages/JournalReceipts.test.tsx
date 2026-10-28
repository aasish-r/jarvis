import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../ui";

const { getEntry, undoReceipt } = vi.hoisted(() => ({
  getEntry: vi.fn(),
  undoReceipt: vi.fn(),
}));

vi.mock("../../api/journal", () => ({
  getEntry,
  undoReceipt,
  saveEntry: vi.fn(),
  extractEntry: vi.fn(),
  listEntryDates: vi.fn(async () => []),
  getDailyReflection: vi.fn(async () => null),
  getWeeklySummary: vi.fn(async () => null),
  getMonthlyReflection: vi.fn(async () => null),
  getMonthlyReflectionHistory: vi.fn(async () => []),
}));

vi.mock("../../api/weekly-summary", () => ({
  getHistory: vi.fn(async () => []),
}));

import { Journal } from "../../pages/Journal";
import type { AutoAddedReceipt, JournalEntry } from "../../types/journal";

const DATE = "2026-10-20";

function entry(overrides: Partial<JournalEntry> = {}): JournalEntry {
  return {
    input_source_id: "entry-1",
    text: "My entry",
    date: DATE,
    extraction_status: "extracted",
    saved_at: "2026-10-20T10:00:00Z",
    auto_added: null,
    ...overrides,
  };
}

function receipt(overrides: Partial<AutoAddedReceipt> = {}): AutoAddedReceipt {
  return {
    receipt_id: "r1",
    count: 2,
    items: [
      { entity_type: "task", entity_id: "t1", label: "Call amma" },
      { entity_type: "meal", entity_id: "m1", label: "Dal and rice" },
    ],
    suggestion_count: 1,
    ...overrides,
  };
}

function undoResult(overrides: Record<string, unknown> = {}) {
  return {
    receipt_id: "r1",
    status: "undone",
    removed: 2,
    kept: 0,
    failed: 0,
    items: [
      {
        entity_type: "task",
        entity_id: "t1",
        label: "Call amma",
        status: "removed",
        detail: null,
      },
      {
        entity_type: "meal",
        entity_id: "m1",
        label: "Dal and rice",
        status: "removed",
        detail: null,
      },
    ],
    ...overrides,
  };
}

function renderJournal() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <MemoryRouter initialEntries={[`/journal?date=${DATE}`]}>
          <Journal />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("Journal extraction receipt line", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getEntry.mockResolvedValue(entry());
  });

  it("shows one quiet line for what Jarvis added and what is waiting", async () => {
    getEntry.mockResolvedValue(entry({ auto_added: receipt() }));

    renderJournal();

    const line = await screen.findByText(/Jarvis added 2 items/);
    expect(line).toHaveTextContent(
      "Jarvis added 2 items · 1 suggestion waiting ·",
    );
    expect(screen.getByRole("button", { name: "Undo" })).toBeInTheDocument();
  });

  it("keeps the singular line when one item and nothing is waiting", async () => {
    getEntry.mockResolvedValue(
      entry({
        auto_added: receipt({
          count: 1,
          items: [{ entity_type: "task", entity_id: "t1", label: "Call amma" }],
          suggestion_count: 0,
        }),
      }),
    );

    renderJournal();

    const line = await screen.findByText(/Jarvis added 1 item/);
    expect(line).toHaveTextContent("Jarvis added 1 item · Undo");
    expect(line).not.toHaveTextContent("suggestion");
  });

  it("shows no line when there is no active receipt", async () => {
    renderJournal();

    await screen.findByRole("textbox");
    expect(screen.queryByText(/Jarvis added/)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Undo" }),
    ).not.toBeInTheDocument();
  });

  it("undoes the receipt, refreshes the journal read and reports the result", async () => {
    getEntry
      .mockResolvedValueOnce(entry({ auto_added: receipt() }))
      .mockResolvedValue(entry());
    undoReceipt.mockResolvedValue(undoResult());

    renderJournal();

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));

    await waitFor(() => expect(undoReceipt).toHaveBeenCalledWith("r1"));
    await waitFor(() =>
      expect(screen.queryByText(/Jarvis added/)).not.toBeInTheDocument(),
    );
    expect(getEntry).toHaveBeenCalledTimes(2);
    const toast = await screen.findByRole("status");
    expect(toast).toHaveTextContent("Undone — removed 2 items.");
  });

  it("reports an honest partial undo", async () => {
    getEntry
      .mockResolvedValueOnce(entry({ auto_added: receipt() }))
      .mockResolvedValue(entry());
    undoReceipt.mockResolvedValue(
      undoResult({
        removed: 1,
        kept: 1,
        items: [
          {
            entity_type: "task",
            entity_id: "t1",
            label: "Call amma",
            status: "removed",
            detail: null,
          },
          {
            entity_type: "meal",
            entity_id: "m1",
            label: "Dal and rice",
            status: "kept",
            detail: "edited since",
          },
        ],
      }),
    );

    renderJournal();

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));

    const toast = await screen.findByRole("status");
    expect(toast).toHaveTextContent(
      "Undone — removed 1 of 2; 1 item had changed since.",
    );
  });

  it("reports an already-undone receipt instead of undoing twice", async () => {
    getEntry
      .mockResolvedValueOnce(entry({ auto_added: receipt() }))
      .mockResolvedValue(entry());
    undoReceipt.mockResolvedValue(
      undoResult({ status: "already_undone", removed: 0, items: [] }),
    );

    renderJournal();

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));

    const toast = await screen.findByRole("status");
    expect(toast).toHaveTextContent("That was already undone.");
  });
});
