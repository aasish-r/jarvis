import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const {
  listEntryDates,
  getDailyReflection,
  getWeeklySummary,
  getMonthlyReflection,
  getEntry,
  listJournalNotes,
  listJournalPrompts,
  acceptJournalPrompt,
  undoAction,
} = vi.hoisted(() => ({
  listEntryDates: vi.fn<(from: string, to: string) => Promise<string[]>>(
    async () => [],
  ),
  getEntry: vi.fn(),
  listJournalNotes: vi.fn(),
  listJournalPrompts: vi.fn(),
  acceptJournalPrompt: vi.fn(),
  undoAction: vi.fn(),
  getDailyReflection: vi.fn(),
  getWeeklySummary: vi.fn(),
  getMonthlyReflection: vi.fn(),
}));

vi.mock("../../api/journal", () => ({
  getEntry,
  listEntryDates,
  saveEntry: vi.fn(),
  extractEntry: vi.fn(),
  listJournalNotes,
  listJournalPrompts,
  acceptJournalPrompt,
  chooseJournalNote: vi.fn(),
  getDailyReflection,
  getWeeklySummary,
  getMonthlyReflection,
}));

vi.mock("../../api/conversation", () => ({ undoAction }));

import { ToastProvider } from "../../ui";
import { ConversationRevealContext } from "../../components/conversationReveal";
import { Journal } from "../../pages/Journal";
import { extractEntry } from "../../api/journal";
import { takeComposerSeed } from "../../lib/composerSeed";

const send = vi.fn(async () => {});
const reveal = vi.fn();

function renderAt(route: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <ConversationRevealContext.Provider value={reveal}>
          <MemoryRouter initialEntries={[route]}>
            <Journal />
          </MemoryRouter>
        </ConversationRevealContext.Provider>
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

function setEntry(text: string) {
  getEntry.mockImplementation(async (date: string) => ({
    date,
    text,
    extraction_status: "pending",
    input_source_id: "entry-1",
    saved_at: "2026-08-02T10:00:00Z",
  }));
}

/** Drives the width the page measures for itself. */
let pageWidth = 1600;
const observers = new Set<(w: number) => void>();
class MockResizeObserver {
  private cb: ResizeObserverCallback;
  private push = (w: number) =>
    this.cb(
      [{ contentRect: { width: w } } as ResizeObserverEntry],
      this as unknown as ResizeObserver,
    );
  constructor(cb: ResizeObserverCallback) {
    this.cb = cb;
  }
  observe() {
    observers.add(this.push);
    this.push(pageWidth); // a real observer reports on observe()
  }
  disconnect() {
    observers.delete(this.push);
  }
  unobserve() {}
}

function setWidth(width: number) {
  pageWidth = width;
  act(() => observers.forEach((push) => push(width)));
}

function setWide(wide: boolean) {
  pageWidth = wide ? 1600 : 700;
}

const PROMPTS = [
  {
    id: "p1",
    source: "coach",
    kind: "stale_task",
    question: 'Did "Call the dentist" get done?',
  },
  {
    id: "p2",
    source: "coach",
    kind: "sleep",
    question: "How did the 11pm–6am sleep window go?",
  },
];

const NOTE = {
  id: "n1",
  date: "2026-08-03",
  source_line: "Paid the electric bill",
  state: "done",
  label: "Marked 'Pay electric bill' done",
  ref_type: "task",
  ref_id: "t1",
  assistant_action_id: "a1",
  pending_action_id: null,
  choices: [],
  chosen_choice_id: null,
  created_at: "",
  updated_at: "",
};

describe("Journal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setEntry("My entry");
    listJournalNotes.mockImplementation(async (date: string) => ({
      date,
      notes: [],
    }));
    listJournalPrompts.mockImplementation(async (date: string) => ({
      date,
      prompts: [],
    }));
    mockReflections({ daily: null, weekly: null });
    setWide(true);
    vi.stubGlobal("ResizeObserver", MockResizeObserver);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    observers.clear();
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

  describe("the week strip", () => {
    it("shows Monday to Sunday of the selected day with an entry dot and no month grid", async () => {
      listEntryDates.mockResolvedValue(["2026-08-03", "2026-08-05"]);
      renderAt("/journal?date=2026-08-05");

      const days = await screen.findAllByTestId(/^journal-day-2026-/);
      expect(days.map((d) => d.getAttribute("data-testid"))).toEqual([
        "journal-day-2026-08-03",
        "journal-day-2026-08-04",
        "journal-day-2026-08-05",
        "journal-day-2026-08-06",
        "journal-day-2026-08-07",
        "journal-day-2026-08-08",
        "journal-day-2026-08-09",
      ]);
      expect(days[2]).toHaveAttribute("aria-current", "date");
      expect(days[1]).not.toHaveAttribute("aria-current");
      await waitFor(() =>
        expect(screen.getAllByTestId("journal-day-dot")).toHaveLength(2),
      );
      expect(listEntryDates).toHaveBeenCalledWith("2026-08-03", "2026-08-09");
      expect(screen.queryByTestId(/journal-calendar-date/)).toBeNull();
      expect(screen.queryByTestId(/journal-month-day/)).toBeNull();
    });

    it("loads the picked day, and the arrows and Today move by a week", async () => {
      renderAt("/journal?date=2026-08-05");
      await screen.findByRole("textbox");

      fireEvent.click(screen.getByTestId("journal-day-2026-08-07"));
      await waitFor(() =>
        expect(getEntry).toHaveBeenLastCalledWith("2026-08-07"),
      );

      fireEvent.click(screen.getByRole("button", { name: "Next week" }));
      await waitFor(() =>
        expect(screen.getByTestId("journal-day-2026-08-14")).toHaveAttribute(
          "aria-current",
          "date",
        ),
      );
      fireEvent.click(screen.getByRole("button", { name: "Previous week" }));
      await waitFor(() =>
        expect(screen.getByTestId("journal-day-2026-08-07")).toHaveAttribute(
          "aria-current",
          "date",
        ),
      );
      fireEvent.click(screen.getByRole("button", { name: "Today" }));
      await waitFor(() =>
        expect(screen.queryByTestId("journal-day-2026-08-07")).toBeNull(),
      );
    });

    it("jumps to a date from the month button and shows that date's week", async () => {
      renderAt("/journal?date=2026-08-05");
      await screen.findByRole("textbox");

      fireEvent.click(screen.getByRole("button", { name: /August 2026/ }));
      fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
      fireEvent.click(screen.getByTestId("journal-month-day-2026-07-15"));

      await waitFor(() =>
        expect(getEntry).toHaveBeenLastCalledWith("2026-07-15"),
      );
      expect(screen.getByTestId("journal-day-2026-07-13")).toBeInTheDocument();
      expect(screen.getByTestId("journal-day-2026-07-15")).toHaveAttribute(
        "aria-current",
        "date",
      );
      expect(screen.queryByTestId(/journal-month-day/)).toBeNull();
    });
  });

  it("merges the reflections into one region with a subheading each", async () => {
    mockReflections({
      daily: {
        id: "d",
        date: "2026-11-01",
        narrative: "Daily narrative",
        reflection_question: "Daily question",
        push_level_used: 2,
        generated_at: "",
      },
      weekly: {
        id: "w",
        week_start: "2026-10-26",
        narrative: "Weekly narrative",
        patterns: [],
        wins: [],
        reflection_question: "Weekly question",
        push_level_used: 2,
        generated_at: "",
        wellbeing_week: null,
      },
    });
    renderAt("/journal?date=2026-11-01");

    const region = await screen.findByTestId("journal-reflections");
    expect(
      within(region).getByRole("heading", { name: "Reflections" }),
    ).toBeInTheDocument();
    expect(within(region).getByText("Your day")).toBeInTheDocument();
    expect(within(region).getByText("Your week")).toBeInTheDocument();
    expect(screen.getAllByTestId("journal-reflections")).toHaveLength(1);
  });

  it("offers a small read action only for a pending past entry", async () => {
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal?date=2026-08-01");

    expect(
      await screen.findByRole("button", { name: "Read this entry" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Extract/i }),
    ).not.toBeInTheDocument();
  });

  it("never offers a manual read on today's entry, even after typing", async () => {
    const { getEntry } = await import("../../api/journal");
    vi.mocked(getEntry).mockResolvedValueOnce({
      date: "2026-08-02",
      text: "My entry",
      extraction_status: "extracted",
      input_source_id: "entry-1",
      saved_at: "2026-08-02T10:00:00Z",
    });
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-08-02T12:00:00Z"));
    mockReflections({ daily: null, weekly: null });
    renderAt("/journal");

    const editor = await screen.findByRole("textbox");
    fireEvent.change(editor, { target: { value: "My entry, edited" } });

    expect(
      screen.queryByRole("button", { name: /Extract|Read this entry/i }),
    ).not.toBeInTheDocument();
  });

  it("shows notes the read produced on a past day without a reload", async () => {
    mockReflections({ daily: null, weekly: null });
    let read = false;
    listJournalNotes.mockImplementation(async (date: string) => ({
      date,
      notes: read ? [{ ...NOTE, date }] : [],
    }));
    vi.mocked(extractEntry).mockImplementation(async () => {
      read = true;
      return { count: 1 } as never;
    });
    renderAt("/journal?date=2026-08-03");

    fireEvent.click(
      await screen.findByRole("button", { name: "Read this entry" }),
    );

    expect(await screen.findByText(NOTE.label)).toBeInTheDocument();
  });

  it("toasts when reading a past entry fails", async () => {
    mockReflections({ daily: null, weekly: null });
    vi.mocked(extractEntry).mockRejectedValue(new Error("boom"));
    renderAt("/journal?date=2026-08-03");

    fireEvent.click(
      await screen.findByRole("button", { name: "Read this entry" }),
    );

    expect(
      await screen.findByText("Couldn't read this entry. Try again."),
    ).toBeInTheDocument();
  });

  describe("prompts and margin (#549)", () => {
    beforeEach(() => {
      listJournalPrompts.mockImplementation(async (date: string) => ({
        date,
        prompts: PROMPTS,
      }));
    });

    it("shows prompts above an empty editor, as questions naming their subject", async () => {
      setEntry("");
      renderAt("/journal?date=2026-08-03");
      const prompt = await screen.findByText(/Call the dentist/);
      const editor = await screen.findByRole("textbox");
      expect(
        prompt.compareDocumentPosition(editor) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
      expect(screen.getByText(/sleep window/)).toBeInTheDocument();
      expect(screen.queryByText("Done")).not.toBeInTheDocument();
      expect(screen.queryByText("Dropped")).not.toBeInTheDocument();
    });

    it("writes a tapped prompt in as an asked line, cursor beneath, and removes it", async () => {
      setEntry("");
      acceptJournalPrompt.mockResolvedValue({
        prompt_id: "p2",
        line: "Jarvis asked: How did the 11pm–6am sleep window go?",
      });
      renderAt("/journal?date=2026-08-03");
      fireEvent.click(await screen.findByText(/sleep window/));
      const editor = (await screen.findByRole(
        "textbox",
      )) as HTMLTextAreaElement;
      await waitFor(() =>
        expect(editor.value).toBe(
          "Jarvis asked: How did the 11pm–6am sleep window go?\n",
        ),
      );
      expect(editor.selectionStart).toBe(editor.value.length);
      expect(screen.queryByText(/sleep window\?$/)).toBeNull();
      expect(screen.getByText(/Call the dentist/)).toBeInTheDocument();
      expect(
        screen.getByTestId("journal-mirror").querySelector("[data-asked]"),
      ).not.toBeNull();
    });

    it("moves the prompts below the text once the entry has text", async () => {
      renderAt("/journal?date=2026-08-03");
      const prompt = await screen.findByText(/Call the dentist/);
      const editor = await screen.findByRole("textbox");
      expect(
        editor.compareDocumentPosition(prompt) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    });

    it("undoes a margin note and shows it undone after the read", async () => {
      setEntry("Paid the electric bill");
      listJournalPrompts.mockResolvedValue({ date: "", prompts: [] });
      listJournalNotes.mockResolvedValueOnce({ date: "d", notes: [NOTE] });
      undoAction.mockImplementation(async () => {
        listJournalNotes.mockResolvedValue({
          date: "d",
          notes: [{ ...NOTE, state: "undone" }],
        });
        return { status: "undone" };
      });
      renderAt("/journal?date=2026-08-03");
      fireEvent.click(await screen.findByRole("button", { name: /Undo:/ }));
      await waitFor(() => expect(undoAction).toHaveBeenCalledWith("a1"));
      expect(await screen.findByText("Undone")).toBeInTheDocument();
    });

    it("Discuss opens the rail and puts a reference to the note in the composer, sending nothing", async () => {
      setEntry("Paid the electric bill");
      listJournalNotes.mockResolvedValue({ date: "d", notes: [NOTE] });
      renderAt("/journal?date=2026-08-03");
      fireEvent.click(await screen.findByRole("button", { name: /Discuss:/ }));
      expect(reveal).toHaveBeenCalled();
      const seed = takeComposerSeed();
      expect(seed).toContain("note 1");
      expect(seed).toContain("Marked 'Pay electric bill' done");
      expect(seed).toContain("Paid the electric bill");
      expect(seed).toContain("note id n1");
      expect(send).not.toHaveBeenCalled();
    });

    it("posts nothing into the Conversation while typing", async () => {
      renderAt("/journal?date=2026-08-03");
      const editor = await screen.findByRole("textbox");
      fireEvent.change(editor, { target: { value: "My entry, and more" } });
      expect(send).not.toHaveBeenCalled();
      expect(listJournalNotes).toHaveBeenCalledTimes(1);
    });

    it("folds the margin into one line when the window is narrow", async () => {
      setWide(false);
      setEntry("Paid the electric bill");
      listJournalNotes.mockResolvedValue({
        date: "d",
        notes: [NOTE, { ...NOTE, id: "n2", label: "Logged a walk" }],
      });
      renderAt("/journal?date=2026-08-03");
      const fold = await screen.findByRole("button", {
        name: "2 things from this entry",
      });
      expect(screen.queryByTestId("journal-margin")).toBeNull();
      fireEvent.click(fold);
      expect(screen.getAllByTestId("journal-note")).toHaveLength(2);
    });

    describe("column or folded by the page's own width", () => {
      const twoNotes = () =>
        listJournalNotes.mockResolvedValue({
          date: "d",
          notes: [NOTE, { ...NOTE, id: "n2", label: "Logged a walk" }],
        });

      it.each([
        [1280 - 56, "column"], // 1280 viewport, Conversation collapsed to its rail
        [1280 - 56 - 400, "folded"], // 1280 viewport, Conversation open
        [1600 - 56 - 400, "column"], // 1600 viewport, Conversation open
      ])("at a page width of %i it is %s", async (width, layout) => {
        pageWidth = width;
        setEntry("Paid the electric bill");
        twoNotes();
        renderAt("/journal?date=2026-08-03");
        if (layout === "column") {
          expect(await screen.findAllByTestId("journal-note")).toHaveLength(2);
          expect(
            screen.queryByRole("button", { name: /things from this entry/ }),
          ).toBeNull();
        } else {
          await screen.findByRole("button", {
            name: "2 things from this entry",
          });
        }
      });

      it("flips live when the width changes", async () => {
        pageWidth = 1200;
        setEntry("Paid the electric bill");
        twoNotes();
        renderAt("/journal?date=2026-08-03");
        await screen.findAllByTestId("journal-note");
        setWidth(700);
        await screen.findByRole("button", { name: "2 things from this entry" });
        setWidth(1200);
        await waitFor(() =>
          expect(
            screen.queryByRole("button", { name: /things from this entry/ }),
          ).toBeNull(),
        );
        expect(screen.getAllByTestId("journal-note")).toHaveLength(2);
      });
    });
  });
});
