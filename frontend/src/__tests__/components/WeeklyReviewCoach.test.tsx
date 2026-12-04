import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { answerMock, startMock, useWeeklyReviewMock, keepLessonMock } =
  vi.hoisted(() => ({
    answerMock: vi.fn(),
    startMock: vi.fn(),
    useWeeklyReviewMock: vi.fn(),
    keepLessonMock: vi.fn(),
  }));

vi.mock("../../api/coaching", () => ({
  keepWeeklyLesson: (...args: unknown[]) => keepLessonMock(...args),
}));

vi.mock("../../hooks/useCoaching", () => ({
  useWeeklyReview: () => useWeeklyReviewMock(),
  useWeeklyReviewAnswer: () => ({ mutate: answerMock, isPending: false }),
  useStartWeeklyReview: () => ({ mutate: startMock, isPending: false }),
}));

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { WeeklyReviewCoach } from "../../components/WeeklyReviewCoach";

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
  );
}

const base = {
  id: "review-1",
  week_start: "2026-10-12",
  week_end: "2026-10-18",
  as_of: "2026-10-20T09:00:00",
  numbers: { planned: 9, done: 6, dropped: 1, open: 0 },
  pattern: { statement: "Thursday: 2 of the last 3 missed.", sample_size: 3 },
  change: null,
  behaviour: null,
};

describe("WeeklyReviewCoach", () => {
  beforeEach(() => {
    answerMock.mockReset();
    startMock.mockReset();
    useWeeklyReviewMock.mockReturnValue({ data: null });
  });

  it("offers to start the review at the weekly moment", () => {
    render(<WeeklyReviewCoach weeklyMoment />);
    fireEvent.click(screen.getByRole("button", { name: "Start the review" }));
    expect(startMock).toHaveBeenCalled();
  });

  it("stays quiet outside the weekly moment", () => {
    const { container } = render(<WeeklyReviewCoach />);
    expect(container).toBeEmptyDOMElement();
  });

  it("hides an untouched draft outside the weekly moment", () => {
    useWeeklyReviewMock.mockReturnValue({ data: { ...base, step: 1 } });
    const { container } = render(<WeeklyReviewCoach />);
    expect(container).toBeEmptyDOMElement();
  });

  it("hides a finished review outside the weekly moment", () => {
    useWeeklyReviewMock.mockReturnValue({ data: { ...base, step: 5 } });
    const { container } = render(<WeeklyReviewCoach />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows counts, never a score", () => {
    useWeeklyReviewMock.mockReturnValue({ data: { ...base, step: 1 } });
    render(<WeeklyReviewCoach weeklyMoment />);
    expect(screen.getByText("What happened")).toBeInTheDocument();
    expect(screen.getByText("Done")).toBeInTheDocument();
    expect(
      screen.getByText("These are counts, not a score."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(answerMock).toHaveBeenCalledWith({
      weekStart: "2026-10-12",
      step: 1,
      answer: {},
    });
  });

  it("states the pattern with its sample size", () => {
    useWeeklyReviewMock.mockReturnValue({ data: { ...base, step: 2 } });
    render(<WeeklyReviewCoach />);
    expect(
      screen.getByText("Thursday: 2 of the last 3 missed."),
    ).toBeInTheDocument();
    expect(screen.getByText("3 occurrences")).toBeInTheDocument();
  });

  it("requires one change before continuing", () => {
    useWeeklyReviewMock.mockReturnValue({ data: { ...base, step: 3 } });
    render(<WeeklyReviewCoach />);
    const continueButton = screen.getByRole("button", { name: "Continue" });
    expect(continueButton).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Move the run to after coffee" },
    });
    expect(continueButton).toBeEnabled();
    fireEvent.click(continueButton);
    expect(answerMock).toHaveBeenCalledWith({
      weekStart: "2026-10-12",
      step: 3,
      answer: { change: "Move the run to after coffee" },
    });
  });

  it("collects behaviour, anchor, bad-day minimum and if–then", async () => {
    useWeeklyReviewMock.mockReturnValue({ data: { ...base, step: 4 } });
    render(<WeeklyReviewCoach />);
    fireEvent.change(screen.getByLabelText("The behaviour"), {
      target: { value: "Run twice" },
    });
    fireEvent.change(screen.getByLabelText("Anchor — when and where"), {
      target: { value: "After coffee" },
    });
    fireEvent.change(screen.getByLabelText("Bad-day minimum"), {
      target: { value: "Ten minutes" },
    });
    fireEvent.change(screen.getByLabelText("If–then"), {
      target: { value: "If it rains, treadmill" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Set the week" }));
    await waitFor(() =>
      expect(answerMock).toHaveBeenCalledWith({
        weekStart: "2026-10-12",
        step: 4,
        answer: {
          text: "Run twice",
          anchor: "After coffee",
          bad_day_minimum: "Ten minutes",
          if_then: "If it rains, treadmill",
        },
      }),
    );
  });

  it("closes with the behaviour and says the coach will ask", () => {
    useWeeklyReviewMock.mockReturnValue({
      data: {
        ...base,
        step: 5,
        behaviour: {
          text: "Run twice",
          anchor: "After coffee",
          bad_day_minimum: "Ten minutes",
          if_then: "it rains, treadmill",
          series_id: "series-1",
        },
      },
    });
    render(<WeeklyReviewCoach weeklyMoment />);
    expect(screen.getByText("Run twice")).toBeInTheDocument();
    expect(
      screen.getByText("The coach will ask about this next week."),
    ).toBeInTheDocument();
  });

  it("pre-fills step 3 with the carried pattern's suggested change", () => {
    useWeeklyReviewMock.mockReturnValue({
      data: {
        ...base,
        step: 3,
        change: null,
        suggested_change:
          "Before each block, write the first small step on the task.",
      },
    });
    render(<WeeklyReviewCoach weeklyMoment />);
    expect(screen.getByRole("textbox")).toHaveValue(
      "Before each block, write the first small step on the task.",
    );
  });

  it("prefers the owner's own answer over the suggestion at step 3", () => {
    useWeeklyReviewMock.mockReturnValue({
      data: {
        ...base,
        step: 3,
        change: "Phone in a drawer",
        suggested_change: "Log out of Instagram",
      },
    });
    render(<WeeklyReviewCoach weeklyMoment />);
    expect(screen.getByRole("textbox")).toHaveValue("Phone in a drawer");
  });

  it("fills step 3 when a suggestion arrives after it opened", () => {
    useWeeklyReviewMock.mockReturnValue({
      data: { ...base, step: 3, change: null },
    });
    const { rerender } = render(<WeeklyReviewCoach weeklyMoment />);
    expect(screen.getByRole("textbox")).toHaveValue("");

    // A pattern carried in from the Focus page refetches the review.
    useWeeklyReviewMock.mockReturnValue({
      data: {
        ...base,
        step: 3,
        change: null,
        suggested_change: "Put Instagram out of reach before each block.",
      },
    });
    rerender(<WeeklyReviewCoach weeklyMoment />);

    expect(screen.getByRole("textbox")).toHaveValue(
      "Put Instagram out of reach before each block.",
    );
  });

  it("offers to keep a change that held as a Planning lesson", async () => {
    keepLessonMock.mockResolvedValue({ id: "memory-1", text: "x" });
    useWeeklyReviewMock.mockReturnValue({
      data: {
        ...base,
        step: 1,
        lesson_offer: {
          text: "For focus, this works: Phone in the drawer.",
          quote: "afternoon blocks clean: 1 of 6 before, 4 of 5 since",
        },
      },
    });
    renderWithClient(<WeeklyReviewCoach weeklyMoment />);
    expect(screen.getByText("Last week's change held")).toBeInTheDocument();
    expect(
      screen.getByText("afternoon blocks clean: 1 of 6 before, 4 of 5 since"),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Keep it as a lesson" }),
    );

    // The server recomputes the offer and ties the lesson to this review.
    await waitFor(() =>
      expect(keepLessonMock).toHaveBeenCalledWith(base.week_start),
    );
    expect(
      await screen.findByText("Saved as a lesson under Planning."),
    ).toBeInTheDocument();
  });

  it("shows no lesson offer when the draft carries none", () => {
    useWeeklyReviewMock.mockReturnValue({ data: { ...base, step: 1 } });
    render(<WeeklyReviewCoach weeklyMoment />);
    expect(
      screen.queryByRole("button", { name: "Keep it as a lesson" }),
    ).not.toBeInTheDocument();
  });
});
