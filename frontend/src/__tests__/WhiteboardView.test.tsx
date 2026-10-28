import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BoardCard, BoardZone, WhiteboardRead } from "../types/whiteboard";
import { getViewComponent } from "../viewComponents/registry";
import { WhiteboardView } from "../viewComponents/WhiteboardView";
import "../viewComponents";

/**
 * The board self-fetches its read (the idle home has no Assistant payload), so
 * the view tests stub the hook and drive it with contract-shaped data.
 */
const state = vi.hoisted(() => ({
  board: null as WhiteboardRead | null,
  loading: false,
}));

vi.mock("../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: state.board, loading: state.loading }),
}));

function mockViewport(isMobile: boolean) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: isMobile,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

function card(overrides: Partial<BoardCard>): BoardCard {
  return {
    task_id: "t1",
    reference: "T-1001",
    title: "Untitled card",
    zone: "today",
    life_area: "work",
    estimated_minutes: null,
    scheduled_date: null,
    scheduled_time: null,
    due_date: null,
    completed_at: null,
    deferred_count: 0,
    carried_days: 0,
    board_rank: null,
    note_color: null,
    added_by: "user",
    ...overrides,
  };
}

function read(
  zones: Partial<Record<BoardZone, BoardCard[]>> = {},
  overrides: Partial<WhiteboardRead> = {},
): WhiteboardRead {
  const complete = {
    today: [],
    this_week: [],
    someday: [],
    crossed_off: [],
    ...zones,
  };
  return {
    date: "2026-10-23",
    order_mode: "coach",
    zones: complete,
    counts: {
      today: complete.today.length,
      this_week: complete.this_week.length,
      someday: complete.someday.length,
      crossed_off: complete.crossed_off.length,
    },
    ...overrides,
  };
}

const DONE_AT = new Date(2026, 9, 23, 14, 5).toISOString();

function populate() {
  state.board = read({
    today: [
      card({
        task_id: "1",
        reference: "T-1043",
        title: "Write the spec",
        estimated_minutes: 30,
        scheduled_date: "2026-10-20",
        carried_days: 3,
        deferred_count: 2,
        board_rank: 1,
      }),
    ],
    this_week: [
      card({
        task_id: "2",
        reference: "T-1044",
        title: "Book the dentist",
        zone: "this_week",
        life_area: "personal",
        scheduled_date: "2026-10-26",
      }),
    ],
    someday: [
      card({
        task_id: "3",
        reference: "T-1045",
        title: "Learn to solder",
        zone: "someday",
      }),
    ],
    crossed_off: [
      card({
        task_id: "4",
        reference: "T-1040",
        title: "Old thing",
        zone: "crossed_off",
        completed_at: DONE_AT,
      }),
    ],
  });
}

function regionNames(): string[] {
  return screen
    .getAllByRole("region")
    .map((region) => region.getAttribute("aria-label") ?? "");
}

describe("WhiteboardView", () => {
  beforeEach(() => {
    state.board = null;
    state.loading = false;
    mockViewport(false);
  });

  it("declares the board registration with fill and its action allowlist", () => {
    const def = getViewComponent("tasks.whiteboard");

    expect(def).toBeDefined();
    expect(def?.title).toBe("Whiteboard");
    expect(def?.form).toBe("pane");
    expect(def?.fill).toBe(true);
    expect(def?.actions?.board_update.capability).toBe("tasks.board_update");
    expect(def?.actions?.complete.capability).toBe("tasks.complete");
  });

  it("puts today and crossed off on the first row and folds the rest", () => {
    populate();

    render(<WhiteboardView payload={{}} />);

    expect(screen.getByTestId("whiteboard-canvas")).toBeInTheDocument();
    expect(regionNames()).toEqual(["Today", "Crossed off"]);
    // The folded row is not only visually hidden: its cards are not rendered.
    expect(screen.queryByText("Book the dentist")).not.toBeInTheDocument();
    expect(screen.queryByText("Learn to solder")).not.toBeInTheDocument();

    const fold = screen.getByRole("button", { name: /this week & someday/i });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    expect(fold).toHaveTextContent("2");

    fireEvent.click(fold);

    // The open row is only the way back: the two panels carry the headings.
    expect(screen.queryByText("This week & Someday")).not.toBeInTheDocument();
    const hide = screen.getByRole("button", {
      name: /hide this week and someday/i,
    });
    expect(hide).toHaveAttribute("aria-expanded", "true");
    expect(regionNames()).toEqual([
      "Today",
      "Crossed off",
      "This week",
      "Someday",
    ]);
    expect(screen.getByText("Book the dentist")).toBeInTheDocument();
    expect(screen.getByText("Learn to solder")).toBeInTheDocument();

    fireEvent.click(hide);

    const foldedAgain = screen.getByRole("button", {
      name: /this week & someday/i,
    });
    expect(foldedAgain).toHaveAttribute("aria-expanded", "false");
    expect(regionNames()).toEqual(["Today", "Crossed off"]);
    expect(screen.queryByText("Book the dentist")).not.toBeInTheDocument();
  });

  it("renders cards, carried marks and done times", () => {
    populate();

    render(<WhiteboardView payload={{}} />);
    fireEvent.click(
      screen.getByRole("button", { name: /this week & someday/i }),
    );

    expect(screen.getByText("Write the spec")).toBeInTheDocument();
    expect(screen.getByText("T-1043")).toBeInTheDocument();
    expect(screen.getByText(/carried 3 days/i)).toBeInTheDocument();
    expect(screen.getByText(/moved 2/i)).toBeInTheDocument();
    expect(screen.getByText("Old thing")).toBeInTheDocument();
    expect(screen.getByText(/14:05/)).toBeInTheDocument();
  });

  it("stays read-only: the canvas offers no board writes", () => {
    populate();

    render(<WhiteboardView payload={{}} />);

    // Folding the second row is a view control, not a write; it is the only
    // button a readable canvas renders.
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(1);
    expect(buttons[0]).toHaveAccessibleName(/this week & someday/i);
  });

  it("shows one quiet prompt and a ghost card when the board is empty", () => {
    state.board = read();

    render(<WhiteboardView payload={{}} />);

    expect(screen.getByText(/nothing on the board yet/i)).toBeInTheDocument();
    expect(screen.getByTestId("whiteboard-ghost-card")).toBeInTheDocument();
    expect(screen.queryByText(/score|streak|overdue|behind/i)).toBeNull();
  });

  it("keeps only crossed-off cards visible with a gentle note", () => {
    state.board = read({
      crossed_off: [
        card({
          task_id: "4",
          reference: "T-1040",
          title: "Old thing",
          zone: "crossed_off",
          completed_at: DONE_AT,
        }),
      ],
    });

    render(<WhiteboardView payload={{}} />);

    expect(screen.getByText(/everything else is clear/i)).toBeInTheDocument();
    expect(screen.getByText("Old thing")).toBeInTheDocument();
    expect(
      screen.queryByTestId("whiteboard-ghost-card"),
    ).not.toBeInTheDocument();
    // The empty second row stays foldable, so a card can be deferred into it.
    expect(
      screen.getByRole("button", { name: /this week & someday/i }),
    ).toHaveTextContent(/show/i);
  });

  it("renders the Today list, not the canvas, at mobile width", () => {
    mockViewport(true);
    populate();

    render(<WhiteboardView payload={{}} />);

    expect(screen.getByTestId("whiteboard-mobile-list")).toBeInTheDocument();
    expect(screen.queryByTestId("whiteboard-canvas")).not.toBeInTheDocument();
    expect(regionNames()).toEqual(["Today", "Crossed off"]);

    // The second row is one folded group on the phone too.
    expect(screen.queryByText("Learn to solder")).not.toBeInTheDocument();
    const fold = screen.getByRole("button", { name: /this week & someday/i });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(fold);
    // Open, the row is only the way back; the section labels carry the heading.
    expect(screen.queryByText("This week & Someday")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /hide this week and someday/i }),
    ).toHaveAttribute("aria-expanded", "true");
    expect(regionNames()).toEqual([
      "Today",
      "Crossed off",
      "This week",
      "Someday",
    ]);
    expect(screen.getByText("Learn to solder")).toBeInTheDocument();
  });

  it("shows the quiet Missed evidence where a closed day would have been", () => {
    state.board = read(
      {},
      {
        evidence: [
          {
            series_id: "s1",
            title: "Meditate",
            missed: 2,
            owed: 1,
            last_missed_on: "2026-10-21",
          },
        ],
      },
    );

    render(<WhiteboardView payload={{}} />);

    const evidence = screen.getByTestId("board-evidence");
    expect(evidence).toBeInTheDocument();
    expect(evidence).toHaveTextContent("Meditate · Missed · 2 · owed · 1");
    // Quiet, never red and never a score: the line is muted body copy.
    expect(evidence.className).not.toMatch(/accent-red/);
    expect(screen.queryByText(/score|streak|overdue|behind/i)).toBeNull();
  });

  it("renders the evidence line on the phone Today list too", () => {
    mockViewport(true);
    state.board = read(
      {},
      {
        evidence: [{ series_id: "s1", title: "Meditate", missed: 1, owed: 0 }],
      },
    );

    render(<WhiteboardView payload={{}} />);

    expect(screen.getByTestId("board-evidence")).toHaveTextContent(
      "Meditate · Missed · 1",
    );
    // A board carrying only evidence is not the empty state.
    expect(
      screen.queryByTestId("whiteboard-ghost-card"),
    ).not.toBeInTheDocument();
  });

  it("shows no evidence line on a clean board", () => {
    state.board = read();

    render(<WhiteboardView payload={{}} />);

    expect(screen.queryByTestId("board-evidence")).not.toBeInTheDocument();
  });

  it("shows a loading state while the read loads", () => {
    state.loading = true;

    render(<WhiteboardView payload={{}} />);

    expect(screen.getByRole("status")).toHaveTextContent(/loading/i);
  });
});
