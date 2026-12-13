import { useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/mental");
vi.mock("../../api/coaching");
vi.mock("../../api/wellbeing");

import {
  getFocusChange,
  getFocusNext,
  acceptFocusNext,
} from "../../api/coaching";
import { acceptFocusTarget, getFocusDay, getFocusWeek } from "../../api/mental";
import { listDomains, upsertDomain } from "../../api/wellbeing";
import { ConversationRevealContext } from "../../components/conversationReveal";
import {
  ConversationSpineContext,
  type ConversationState,
} from "../../components/useConversationSpine";
import { Focus } from "../../pages/Focus";
import { ToastProvider } from "../../ui";
import type { FocusDay, FocusWeek } from "../../types/mental";

function dayRow(day: string, over: Record<string, unknown> = {}) {
  return {
    day,
    focused_min: 60,
    planned_min: 90,
    target_min: 120,
    in_focus_opens: 2,
    in_focus_minutes: 10,
    outside_minutes: 30,
    outside_opens: 4,
    future: false,
    ...over,
  };
}

function makeWeek(over: Partial<FocusWeek> = {}): FocusWeek {
  const days = [
    "2026-11-30",
    "2026-12-01",
    "2026-12-02",
    "2026-12-03",
    "2026-12-04",
    "2026-12-05",
    "2026-12-06",
  ].map((d) => dayRow(d));
  return {
    period: "week",
    start: "2026-11-30",
    end: "2026-12-06",
    previous_start: "2026-11-23",
    previous_end: "2026-11-29",
    today: "2026-12-04",
    figures: {
      focused_minutes: { value: 300, previous: 240, change: 60 },
      target_minutes: 120,
      target_days_hit: { value: 2, previous: 1, change: 1 },
      target_days: 5,
      in_focus_opens: { value: 9, previous: 12, change: -3 },
      follow_through: {
        done: 6,
        dropped: 2,
        previous_done: 4,
        previous_dropped: 3,
      },
      avg_focus_rating: { value: 3.5, previous: null, change: null },
    },
    days,
    in_focus_apps: [],
    outside_apps: [
      {
        label: "YouTube",
        opens: 10,
        minutes: 80,
        previous_opens: 8,
        previous_minutes: 60,
      },
    ],
    outside_totals: {
      minutes: 210,
      opens: 28,
      previous_minutes: 180,
      previous_opens: 20,
    },
    target: {
      rule_id: "r1",
      rule_text: "Focus 2h a day",
      minutes: 120,
      offer: null,
    },
    lessons: [],
    why: {
      answer_count: 3,
      min_answers: 10,
      themes: [],
      pauses: { total: 3, back: 1, skip: 1, answered: 3 },
    },
    ...over,
  } as FocusWeek;
}

function makeDay(over: Partial<FocusDay> = {}): FocusDay {
  return {
    date: "2026-12-04",
    today: "2026-12-04",
    focused_minutes: 124,
    planned_minutes: 150,
    target_minutes: 120,
    block_count: 2,
    in_focus_opens: 3,
    outside_minutes: 48,
    detail: {
      date: "2026-12-04",
      ribbon_start_hour: 7,
      ribbon_end_hour: 23,
      blocks: [
        {
          id: "b1",
          start_time: "09:00",
          end_time: "10:00",
          title: "Write report",
          status: "done",
          planned_minutes: 60,
          focused_minutes: 45,
          opens: 2,
          breaker_app: "Instagram",
          first_slip_minute: 12,
          check_in: { focus_rating: 4, work_rating: 3, note: "Phone nearby" },
        },
        {
          id: "b2",
          start_time: "14:00",
          end_time: "15:00",
          title: "Read",
          status: "cancelled",
          planned_minutes: 60,
          focused_minutes: 0,
          opens: 0,
          breaker_app: null,
          first_slip_minute: null,
          check_in: null,
        },
      ],
      marks: [
        { minute: 552, label: "Instagram", minutes: 5, in_focus: true },
        { minute: 1200, label: "YouTube", minutes: 20, in_focus: false },
      ],
    },
    pauses: [
      {
        id: "p1",
        time: "10:20",
        label: "YouTube",
        outcome: "answered",
        answer: "needed a break",
      },
      {
        id: "p2",
        time: "10:40",
        label: "WhatsApp",
        outcome: "back",
        answer: null,
      },
    ],
    pause_counts: { total: 2, back: 1, skip: 0, answered: 1 },
    ...over,
  };
}

const send = vi.fn();
const reveal = vi.fn();
const probe = { search: "" };

function Probe() {
  const { search } = useLocation();
  useEffect(() => {
    probe.search = search;
  }, [search]);
  return null;
}

function renderPage(
  initial = "/focus?period=week&start=2026-11-30",
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  const spine = { send } as unknown as ConversationState;
  return render(
    <MemoryRouter initialEntries={[initial]}>
      <Probe />
      <ConversationSpineContext.Provider value={spine}>
        <ConversationRevealContext.Provider value={reveal}>
          <QueryClientProvider client={client}>
            <ToastProvider>
              <Focus />
            </ToastProvider>
          </QueryClientProvider>
        </ConversationRevealContext.Provider>
      </ConversationSpineContext.Provider>
    </MemoryRouter>,
  );
}

function notImplemented() {
  return Object.assign(new Error("501"), {
    isAxiosError: true,
    response: { status: 501 },
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.setSystemTime(new Date("2026-12-04T10:00:00"));
  vi.mocked(getFocusWeek).mockResolvedValue(makeWeek());
  vi.mocked(getFocusDay).mockResolvedValue(makeDay());
  vi.mocked(getFocusChange).mockRejectedValue(notImplemented());
  vi.mocked(getFocusNext).mockRejectedValue(notImplemented());
});

describe("Focus page", () => {
  it("titles the page Focus, with no habits, in the specified order, and quiet empty states while coaching answers 501", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "Focus" })).toBeVisible();
    expect(screen.queryByText(/habit/i)).not.toBeInTheDocument();
    await screen.findByTestId("focus-change");
    await waitFor(() =>
      expect(screen.getByText(/No change set yet/)).toBeVisible(),
    );
    expect(screen.getByText(/No pattern yet/)).toBeVisible();
    expect(screen.getByText(/3 of 10 answers so far/)).toBeVisible();
    const order = [
      "focus-change",
      "focus-figures",
      "focus-trends",
      "focus-outside",
      "focus-why",
      "focus-next",
      "focus-target",
      "focus-lessons",
    ].map((id) => screen.getByTestId(id));
    for (let i = 1; i < order.length; i += 1) {
      expect(
        order[i - 1].compareDocumentPosition(order[i]) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    }
  });

  it("shows five figures with changes and follow-through as counts, never undefined", async () => {
    renderPage();
    const figures = await screen.findByTestId("focus-figures");
    expect(within(figures).getByText("5h")).toBeVisible();
    expect(within(figures).getByText(/\+1h vs last week/)).toBeVisible();
    expect(within(figures).getByText("2 of 5")).toBeVisible();
    expect(within(figures).getByText("6 done · 2 dropped")).toBeVisible();
    expect(figures.textContent).not.toMatch(/undefined/);
    expect(within(figures).getByText(/−3 vs last week/)).toBeVisible();
  });

  it("moves by the period with the arrows and holds it in the URL", async () => {
    renderPage();
    await screen.findByTestId("focus-figures");
    fireEvent.click(screen.getByRole("button", { name: "Previous week" }));
    expect(probe.search).toContain("start=2026-11-23");
    fireEvent.click(screen.getByRole("button", { name: "Month" }));
    expect(probe.search).toContain("period=month");
    expect(probe.search).toContain("start=2026-11-01");
    expect(getFocusWeek).toHaveBeenLastCalledWith("2026-11-01", "month");
  });

  it("draws one measure per chart with a target line, hover values and a change marker", async () => {
    vi.mocked(getFocusChange).mockResolvedValue({
      week_start: "2026-11-30",
      change: {
        behaviour: "Phone in the other room",
        anchor: "a",
        if_then: "If I sit down, then phone away",
        bad_day_minimum: "10 minutes",
      },
      started_on: "2026-12-01",
      source: null,
      before: null,
      since: null,
      statement: "afternoon blocks clean: 1 of 6 before, 2 of 3 since",
    });
    renderPage();
    expect(
      await screen.findByText(
        /afternoon blocks clean: 1 of 6 before, 2 of 3 since/,
      ),
    ).toBeVisible();
    expect(screen.getByText("On a bad day: 10 minutes")).toBeVisible();
    await waitFor(() =>
      expect(
        screen.getByTestId("chart-focused-change-start"),
      ).toBeInTheDocument(),
    );
    expect(screen.getByTestId("chart-focused-target")).toHaveTextContent(
      "Target 2h",
    );
    expect(
      screen.getByTestId("chart-opens-2026-12-01").querySelector("title"),
    ).toHaveTextContent("1 Dec: 2 opens during focus");
    expect(
      screen.getByTestId("chart-minutes-2026-12-01").querySelector("title"),
    ).toHaveTextContent("10m during focus");
  });

  it("keeps outside-focus time neutral: no red, no 'distraction'", async () => {
    renderPage();
    const outside = await screen.findByTestId("focus-outside");
    expect(outside.textContent).not.toMatch(/distraction/i);
    expect(outside.innerHTML).not.toMatch(/accent-red/);
    expect(within(outside).getByText(/YouTube/)).toBeVisible();
    expect(within(outside).getByText(/3h 30m · 28 opens/)).toBeVisible();
  });

  it("shows themes with their idea and wires Mark as work, Ask Jarvis and Make this next week's change", async () => {
    vi.mocked(getFocusWeek).mockResolvedValue(
      makeWeek({
        why: {
          answer_count: 12,
          min_answers: 10,
          pauses: { total: 14, back: 3, skip: 2, answered: 12 },
          themes: [
            {
              label: "checking the group chat",
              count: 5,
              example_quote: "just wanted to see",
              reason: null,
              idea: {
                text: "Ask about it",
                action: "ask_jarvis",
                tracked_item_id: null,
              },
            },
            {
              label: "needed it for work",
              count: 4,
              example_quote: "looking up docs",
              reason: null,
              idea: {
                text: "It's work",
                action: "mark_as_work",
                tracked_item_id: "t1",
              },
            },
            {
              label: "too hard to start",
              count: 3,
              example_quote: "no idea where to begin",
              reason: "too_hard",
              idea: {
                text: "Shrink it",
                action: "make_change",
                tracked_item_id: null,
              },
            },
          ],
        },
      }),
    );
    vi.mocked(listDomains).mockResolvedValue([
      {
        id: "t1",
        domain: "docs.example.com",
        kind: "web",
        app_package: null,
        category: "social",
        enabled: true,
        capture_titles: false,
      },
    ]);
    vi.mocked(upsertDomain).mockResolvedValue({} as never);
    vi.mocked(acceptFocusNext).mockResolvedValue({
      week_start: "2026-12-07",
      pattern: {
        id: "p",
        statement: "s",
        sample_size: 3,
        proposed_change: "Start with the smallest step.",
        source: { kind: "pause_theme", measure: "theme_answers" },
      },
    });
    renderPage();
    const why = await screen.findByTestId("focus-why");
    expect(within(why).getByText(/“just wanted to see”/)).toBeVisible();

    fireEvent.click(within(why).getByRole("button", { name: "Ask Jarvis" }));
    expect(reveal).toHaveBeenCalled();
    expect(send).toHaveBeenCalledWith(
      expect.stringContaining("checking the group chat"),
    );

    fireEvent.click(within(why).getByRole("button", { name: "Mark as work" }));
    await waitFor(() =>
      expect(upsertDomain).toHaveBeenCalledWith(
        expect.objectContaining({
          domain: "docs.example.com",
          category: "professional",
        }),
      ),
    );

    fireEvent.click(
      within(why).getByRole("button", { name: "Make this next week's change" }),
    );
    await waitFor(() =>
      expect(acceptFocusNext).toHaveBeenCalledWith({
        theme: "too hard to start",
        start: "2026-11-30",
        period: "week",
      }),
    );
    await waitFor(() =>
      expect(send).toHaveBeenCalledWith(
        expect.stringContaining("Start with the smallest step."),
      ),
    );
    // The follow-up names the review the pattern landed in.
    expect(send).toHaveBeenCalledWith(
      expect.stringContaining("Weekly review for the week starting 2026-12-07"),
    );
  });

  it("shows exactly one pattern in Next to try with its sample size", async () => {
    vi.mocked(getFocusNext).mockResolvedValue({
      pattern: {
        id: "p1",
        statement: "Mornings are clean 5 of 6 times, afternoons 1 of 6",
        sample_size: 12,
        proposed_change: "Put deep work before lunch",
        source: { kind: "timing", measure: "clean_blocks" },
      },
    });
    renderPage();
    expect(await screen.findByText("Put deep work before lunch")).toBeVisible();
    expect(screen.getByText("(12 blocks)")).toBeVisible();
  });

  it("states a pause-theme pattern's sample in answers, not blocks", async () => {
    vi.mocked(getFocusNext).mockResolvedValue({
      pattern: {
        id: "p2",
        statement: "5 of your 12 answers at the pause: “stuck”.",
        sample_size: 12,
        proposed_change: "Write the first small step",
        source: { kind: "pause_theme", measure: "theme_answers" },
      },
    });
    renderPage();
    expect(await screen.findByText("Write the first small step")).toBeVisible();
    expect(screen.getByText("(12 answers)")).toBeVisible();
    expect(screen.queryByText(/blocks\)/)).toBeNull();
  });

  it("carrying a pattern in marks the Weekly review stale too", async () => {
    vi.mocked(getFocusNext).mockResolvedValue({
      pattern: {
        id: "p1",
        statement: "Instagram broke 4 of your last 6 focus blocks.",
        sample_size: 6,
        proposed_change: "Log out of Instagram",
        source: { kind: "breaker_app", measure: "app_breaks" },
      },
    });
    vi.mocked(acceptFocusNext).mockResolvedValue({
      week_start: "2026-11-23",
      pattern: {
        id: "p1",
        statement: "Instagram broke 4 of your last 6 focus blocks.",
        sample_size: 6,
        proposed_change: "Log out of Instagram",
        source: { kind: "breaker_app", measure: "app_breaks" },
      },
    });
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    client.setQueryData(["coaching", "review", "2026-11-23"], { step: 2 });
    renderPage(undefined, client);
    const next = await screen.findByTestId("focus-next");
    fireEvent.click(
      await within(next).findByRole("button", {
        name: "Make this next week's change",
      }),
    );
    await waitFor(() =>
      expect(acceptFocusNext).toHaveBeenCalledWith({ pattern_id: "p1" }),
    );
    await waitFor(() =>
      expect(
        client.getQueryState(["coaching", "review", "2026-11-23"])
          ?.isInvalidated,
      ).toBe(true),
    );
    expect(send).toHaveBeenCalledWith(
      expect.stringContaining("Weekly review for the week starting 2026-11-23"),
    );
  });

  it("offers a target change, accepts it, and refetches on 409", async () => {
    vi.mocked(getFocusWeek).mockResolvedValue(
      makeWeek({
        target: {
          rule_id: "r1",
          rule_text: "x",
          minutes: 120,
          offer: {
            direction: "raise",
            from_minutes: 120,
            to_minutes: 135,
            count: 4,
            of_days: 5,
            statement: "You hit 2h on 4 of the last 5 weekdays.",
          },
        },
      }),
    );
    vi.mocked(acceptFocusTarget).mockRejectedValue(
      Object.assign(new Error("409"), {
        isAxiosError: true,
        response: { status: 409 },
      }),
    );
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: "Raise to 2h 15m" }),
    );
    await waitFor(() =>
      expect(acceptFocusTarget).toHaveBeenCalledWith({
        direction: "raise",
        to_minutes: 135,
      }),
    );
    await waitFor(() => expect(getFocusWeek).toHaveBeenCalledTimes(2));
  });

  it("shows no Best hours graph and no Today card in Week or Month, with the named sections", async () => {
    renderPage();
    await screen.findByTestId("focus-figures");
    for (const name of [
      "Focused time",
      "Distraction during focus",
      "Where your time went",
      "Why you opened them during focus",
      "Next to try",
      "Target",
      "What works for you",
    ]) {
      expect(screen.getAllByText(name).length).toBeGreaterThan(0);
    }
    for (const view of ["Week", "Month"]) {
      fireEvent.click(screen.getByRole("button", { name: view }));
      await screen.findByTestId("focus-figures");
      expect(screen.queryByTestId("focus-best-hours")).toBeNull();
      expect(screen.queryByTestId("focus-today")).toBeNull();
      expect(screen.queryByText("Best hours")).toBeNull();
      expect(screen.queryByRole("heading", { name: "Today" })).toBeNull();
    }
  });

  describe("the Day view", () => {
    it("opens on Day with the day's figures, timeline, pauses and Next to try", async () => {
      renderPage("/focus");
      expect(
        await screen.findByRole("button", { name: "Day", pressed: true }),
      ).toBeVisible();
      expect(getFocusDay).toHaveBeenCalledWith("2026-12-04");
      expect(getFocusWeek).not.toHaveBeenCalled();
      const figures = await screen.findByTestId("focus-figures");
      expect(within(figures).getByText("2h 4m")).toBeVisible();
      expect(figures).toHaveTextContent("target 2h, reached");
      expect(figures).toHaveTextContent("Opens during focus");
      expect(figures).toHaveTextContent("48 min");
      expect(screen.getByTestId("focus-timeline")).toBeVisible();
      expect(screen.getByTestId("timeline-block-b2")).toBeInTheDocument();
      const row = screen.getByTestId("day-block-b1");
      expect(row).toHaveTextContent("09:00–10:00");
      expect(row).toHaveTextContent("worked 45m of 1h");
      expect(row).toHaveTextContent("Broken by Instagram");
      const pauses = screen.getByTestId("focus-pauses");
      expect(pauses).toHaveTextContent("You answered 1 of 2.");
      expect(pauses).toHaveTextContent("YouTube");
      expect(pauses).toHaveTextContent("“needed a break”");
      expect(screen.getByTestId("focus-next")).toBeVisible();
    });

    it("moves one day at a time and cannot pass today", async () => {
      renderPage("/focus");
      await screen.findByTestId("focus-figures");
      expect(screen.getByRole("button", { name: "Next day" })).toBeDisabled();
      fireEvent.click(screen.getByRole("button", { name: "Previous day" }));
      expect(probe.search).toContain("start=2026-12-03");
      await waitFor(() =>
        expect(getFocusDay).toHaveBeenLastCalledWith("2026-12-03"),
      );
      expect(screen.getByRole("button", { name: "Next day" })).toBeEnabled();
      renderPage("/focus?period=day&start=2026-12-25");
      await waitFor(() =>
        expect(getFocusDay).toHaveBeenLastCalledWith("2026-12-04"),
      );
    });

    it("shows a running block as a marker with no Finish or any button of its own", async () => {
      vi.mocked(getFocusDay).mockResolvedValue(
        makeDay({
          detail: {
            date: "2026-12-04",
            ribbon_start_hour: 7,
            ribbon_end_hour: 23,
            blocks: [
              {
                id: "run",
                start_time: "09:30",
                end_time: "10:12",
                title: "Jarvis UX revamp",
                status: "in_progress",
                planned_minutes: 42,
                focused_minutes: 42,
                opens: 0,
                breaker_app: null,
                first_slip_minute: null,
                check_in: null,
              },
            ],
            marks: [],
          },
        }),
      );
      renderPage("/focus");
      const row = await screen.findByTestId("day-block-run");
      expect(row).toHaveTextContent("09:30–");
      expect(row).toHaveTextContent("42m so far");
      expect(row).toHaveTextContent("Running");
      expect(screen.getByTestId("timeline-running-marker")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /finish/i })).toBeNull();
      expect(within(row).queryByRole("button")).toBeNull();
    });

    it("shows an empty state for a past day with no focus", async () => {
      vi.mocked(getFocusDay).mockResolvedValue(
        makeDay({
          date: "2026-12-01",
          focused_minutes: 0,
          planned_minutes: 0,
          block_count: 0,
          in_focus_opens: 0,
          outside_minutes: 0,
          detail: {
            date: "2026-12-01",
            ribbon_start_hour: 7,
            ribbon_end_hour: 23,
            blocks: [],
            marks: [],
          },
          pauses: [],
          pause_counts: { total: 0, back: 0, skip: 0, answered: 0 },
        }),
      );
      renderPage("/focus?period=day&start=2026-12-01");
      expect(await screen.findByText("No focus on this day.")).toBeVisible();
    });

    it("carries the day into Week and back", async () => {
      renderPage("/focus?period=day&start=2026-12-02");
      await screen.findByTestId("focus-figures");
      fireEvent.click(screen.getByRole("button", { name: "Week" }));
      expect(probe.search).toContain("period=week");
      expect(probe.search).toContain("start=2026-11-30");
      fireEvent.click(screen.getByRole("button", { name: "Day" }));
      expect(probe.search).toContain("period=day");
    });
  });

  it("lists lessons with when and where they were saved", async () => {
    vi.mocked(getFocusWeek).mockResolvedValue(
      makeWeek({
        lessons: [
          {
            id: "l1",
            text: "Mornings work",
            quote: null,
            saved_at: "2026-11-20T08:00:00Z",
            saved_from: "Weekly review, Planning",
          },
        ],
      }),
    );
    renderPage();
    const lessons = await screen.findByTestId("focus-lessons");
    expect(within(lessons).getByText("Mornings work")).toBeVisible();
    expect(lessons).toHaveTextContent(
      "Saved 2026-11-20 · Weekly review, Planning",
    );
  });
});
