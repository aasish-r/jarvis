import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../ui";
import { CoachMargin, type CoachMarginProps } from "../components/CoachMargin";
import type {
  BoardLearningCard,
  BoardObservation,
  BoardSuggestion,
} from "../api/coaching";

const OBSERVATION: BoardObservation = {
  signal_id: "sig-1",
  statement: "Four work cards sit on today.",
  question: "Still the day you want?",
  sample_size: 4,
  provenance: "from today's board",
};

const SUGGESTIONS: BoardSuggestion[] = [
  {
    id: "sug-1",
    title: "Write the release note",
    reason: "quick win · 15 min",
    kind: "quick_win",
    section: "today",
    task_title: "Write the release note",
    task_id: "task-1",
  },
  {
    id: "sug-2",
    title: "Book the dentist",
    reason: "parked 21 days",
    kind: "stale",
    section: "worth_a_look",
    task_title: "Book the dentist",
    task_id: "task-2",
  },
];

const WEEK_SUGGESTION: BoardSuggestion = {
  id: "sug-3",
  title: "'Write the talk' is due Thursday — give it a day",
  reason: "due Thu 27 Oct",
  kind: "due_this_week",
  section: "this_week",
  task_title: "Write the talk",
  task_id: "task-3",
  on_date: "2026-10-27",
};

const LEARNING: BoardLearningCard = {
  learning_id: "learn-1",
  title: "Mornings are for writing",
  lesson: "Deep work before the first meeting is the pattern that holds.",
  evidence_count: 3,
  source_date: "2026-10-18",
};

function props(overrides: Partial<CoachMarginProps> = {}): CoachMarginProps {
  return {
    observation: null,
    ambientLine: null,
    suggestions: [],
    learningCard: null,
    more: false,
    onDismiss: vi.fn(),
    onAcceptSuggestion: vi.fn(),
    onDiscussSuggestion: vi.fn(),
    ...overrides,
  };
}

function renderMargin(overrides: Partial<CoachMarginProps> = {}) {
  const value = props(overrides);
  render(
    <ToastProvider>
      <CoachMargin {...value} />
    </ToastProvider>,
  );
  return value;
}

describe("CoachMargin", () => {
  it("renders nothing when the coach has nothing to say", () => {
    const { container } = render(
      <ToastProvider>
        <CoachMargin {...props()} />
      </ToastProvider>,
    );

    expect(container.querySelector('[data-testid="coach-margin"]')).toBeNull();
  });

  it("renders one observation with its statement, question, sample and provenance", () => {
    renderMargin({ observation: OBSERVATION });

    const margin = screen.getByTestId("coach-margin");
    expect(margin).toHaveTextContent("Four work cards sit on today.");
    expect(screen.getByText("Still the day you want?")).toBeInTheDocument();
    const meta = screen.getByTestId("coach-observation-meta");
    expect(meta).toHaveTextContent("4");
    expect(meta).toHaveTextContent("from today's board");
  });

  it("opens the quiet why-this explanation without leaving the board", () => {
    renderMargin({ observation: OBSERVATION });

    expect(screen.queryByTestId("coach-why")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Why this?" }));
    expect(screen.getByTestId("coach-why")).toHaveTextContent(
      "from today's board",
    );
  });

  it("dismisses the observation", () => {
    const value = renderMargin({ observation: OBSERVATION });

    fireEvent.click(
      screen.getByRole("button", { name: "Dismiss observation" }),
    );

    expect(value.onDismiss).toHaveBeenCalledTimes(1);
  });

  it("discloses a second observation without stacking it", () => {
    renderMargin({ observation: OBSERVATION, more: true });

    expect(screen.getByText("1 more observation")).toBeInTheDocument();
    // Only the one observation is rendered; the second is a disclosure.
    expect(screen.getAllByTestId("coach-observation")).toHaveLength(1);
  });

  it("keeps the coach line in the margin and offers no dismiss control", () => {
    renderMargin({ ambientLine: "That makes three work items." });

    expect(screen.getByTestId("coach-ambient")).toHaveTextContent(
      "That makes three work items.",
    );
    expect(
      screen.queryByRole("button", { name: "Dismiss coach line" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Reply in chat" }),
    ).not.toBeInTheDocument();
  });

  it("groups suggestions by destination and accepts a quick win on today", () => {
    const value = renderMargin({ suggestions: SUGGESTIONS });

    expect(screen.getByTestId("coach-suggestions-today")).toHaveTextContent(
      "Add to today",
    );
    expect(
      screen.getByTestId("coach-suggestions-worth_a_look"),
    ).toHaveTextContent("Worth a look");
    // A section with nothing under it is not rendered.
    expect(
      screen.queryByTestId("coach-suggestions-this_week"),
    ).not.toBeInTheDocument();
    expect(screen.getAllByTestId("coach-suggestion")).toHaveLength(2);
    expect(screen.getByText("Write the release note")).toBeInTheDocument();
    expect(screen.getByText("parked 21 days")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", {
        name: "Add to today: Write the release note",
      }),
    );

    expect(value.onAcceptSuggestion).toHaveBeenCalledWith(SUGGESTIONS[0]);
  });

  it("never repeats the card the observation note names", () => {
    renderMargin({
      observation: { ...OBSERVATION, subject_task_id: "task-1" },
      suggestions: SUGGESTIONS,
    });

    // The quick win names task-1, the same card as the note above it.
    expect(
      screen.queryByText("Write the release note"),
    ).not.toBeInTheDocument();
    expect(screen.getAllByTestId("coach-suggestion")).toHaveLength(1);
    expect(
      screen.getByTestId("coach-suggestions-worth_a_look"),
    ).toBeInTheDocument();
  });

  it("renders the three destination sections in order when all have cards", () => {
    renderMargin({ suggestions: [...SUGGESTIONS, WEEK_SUGGESTION] });

    const sections = screen.getAllByTestId(/^coach-suggestions-/);
    expect(sections).toHaveLength(3);
    expect(sections[0]).toHaveTextContent("Add to today");
    expect(sections[1]).toHaveTextContent("Add to this week");
    expect(sections[2]).toHaveTextContent("Worth a look");

    const weekSection = screen.getByTestId("coach-suggestions-this_week");
    expect(weekSection).toHaveTextContent("due Thu 27 Oct");
    expect(
      within(weekSection).getByRole("button", {
        name: "Add to this week: Write the talk",
      }),
    ).toBeInTheDocument();
  });

  it("keeps decision suggestions Discuss-only instead of offering a guess", () => {
    renderMargin({ suggestions: SUGGESTIONS });

    // The stale suggestion is a question ("keep it or let it go?"): it offers
    // a conversation, never a one-tap write that would have to guess the answer.
    const stale = screen.getAllByTestId("coach-suggestion")[1];
    expect(stale).toHaveTextContent("Book the dentist");
    expect(
      within(stale).getByRole("button", { name: "Discuss Book the dentist" }),
    ).toBeInTheDocument();
    expect(
      within(stale).queryByRole("button", {
        name: /Keep it today|Add to today|Add to this week/,
      }),
    ).not.toBeInTheDocument();
  });

  it("discusses a suggestion as a normal chat turn", () => {
    const value = renderMargin({ suggestions: SUGGESTIONS });

    fireEvent.click(
      screen.getByRole("button", {
        name: "Discuss Write the release note",
      }),
    );

    expect(value.onDiscussSuggestion).toHaveBeenCalledWith(SUGGESTIONS[0]);
  });

  it("renders one taped learning card with its evidence count", () => {
    renderMargin({ learningCard: LEARNING });

    const card = screen.getByTestId("coach-learning");
    expect(card).toHaveTextContent("Mornings are for writing");
    expect(card).toHaveTextContent("Deep work before the first meeting");
    expect(card).toHaveTextContent("3");
    expect(card).toHaveTextContent("2026-10-18");
  });

  it("shows the learning card only when it has evidence", () => {
    renderMargin({ learningCard: null });

    expect(screen.queryByTestId("coach-learning")).not.toBeInTheDocument();
  });
});

describe("CoachMargin click targets", () => {
  it("opens the suggestion's task when its title and reason are clicked", () => {
    const value = renderMargin({
      suggestions: SUGGESTIONS,
      onOpenSuggestionTask: vi.fn(),
    });

    const openTask = screen.getByRole("button", {
      name: "Open task: Write the release note",
    });
    expect(openTask).toHaveAttribute("tabindex", "0");
    expect(openTask).toHaveTextContent("quick win · 15 min");

    fireEvent.click(openTask);

    expect(value.onOpenSuggestionTask).toHaveBeenCalledWith(SUGGESTIONS[0]);
    // The click target is the copy only, never the action row.
    expect(value.onAcceptSuggestion).not.toHaveBeenCalled();
    expect(value.onDiscussSuggestion).not.toHaveBeenCalled();
  });

  it("opens the task from the suggestion copy with Enter and Space", () => {
    const value = renderMargin({
      suggestions: [WEEK_SUGGESTION],
      onOpenSuggestionTask: vi.fn(),
    });

    const openTask = screen.getByRole("button", {
      name: "Open task: Write the talk",
    });
    fireEvent.keyDown(openTask, { key: "Enter" });
    expect(value.onOpenSuggestionTask).toHaveBeenCalledWith(WEEK_SUGGESTION);

    fireEvent.keyDown(openTask, { key: " " });
    expect(value.onOpenSuggestionTask).toHaveBeenCalledTimes(2);
  });

  it("keeps accept and Discuss their own gestures and never opens the task", () => {
    const value = renderMargin({
      suggestions: SUGGESTIONS,
      onOpenSuggestionTask: vi.fn(),
    });

    fireEvent.click(
      screen.getByRole("button", {
        name: "Add to today: Write the release note",
      }),
    );
    expect(value.onAcceptSuggestion).toHaveBeenCalledWith(SUGGESTIONS[0]);
    expect(value.onOpenSuggestionTask).not.toHaveBeenCalled();

    fireEvent.click(
      screen.getByRole("button", { name: "Discuss Book the dentist" }),
    );
    expect(value.onDiscussSuggestion).toHaveBeenCalledWith(SUGGESTIONS[1]);
    expect(value.onOpenSuggestionTask).not.toHaveBeenCalled();
  });

  it("opens the learning by clicking the card itself", () => {
    const value = renderMargin({
      learningCard: LEARNING,
      onOpenLearning: vi.fn(),
    });

    const card = screen.getByRole("button", {
      name: "Open learning: Mornings are for writing",
    });
    expect(card).toHaveAttribute("tabindex", "0");
    // The evidence meta stays on the card; only the extra button is gone.
    expect(card).toHaveTextContent("3 reflections · 2026-10-18");
    expect(screen.queryByText("Open evidence")).not.toBeInTheDocument();

    fireEvent.click(card);

    expect(value.onOpenLearning).toHaveBeenCalledWith(LEARNING);
  });

  it("opens the learning from the card with Enter and Space", () => {
    const value = renderMargin({
      learningCard: LEARNING,
      onOpenLearning: vi.fn(),
    });

    const card = screen.getByRole("button", {
      name: "Open learning: Mornings are for writing",
    });
    fireEvent.keyDown(card, { key: "Enter" });
    expect(value.onOpenLearning).toHaveBeenCalledWith(LEARNING);

    fireEvent.keyDown(card, { key: " " });
    expect(value.onOpenLearning).toHaveBeenCalledTimes(2);
  });

  it("stays read-only when the open callbacks are omitted", () => {
    renderMargin({ suggestions: SUGGESTIONS, learningCard: LEARNING });

    // No card advertises itself as a button without a way to open it.
    expect(
      screen.queryByRole("button", { name: /^Open task:/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^Open learning:/ }),
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("coach-learning")).not.toHaveAttribute("role");
    expect(screen.getByTestId("coach-learning")).not.toHaveAttribute(
      "tabindex",
    );
    expect(screen.getAllByTestId("coach-suggestion")[0]).not.toHaveAttribute(
      "role",
    );
    // The action row is untouched by the read-only state.
    expect(
      screen.getByRole("button", {
        name: "Add to today: Write the release note",
      }),
    ).toBeInTheDocument();
  });
});

describe("CoachMargin mobile strip", () => {
  it("keeps TODAY first: one observation and the coach line, with the rest disclosed", () => {
    renderMargin({
      layout: "mobile",
      observation: OBSERVATION,
      ambientLine: "That makes three work items.",
      suggestions: SUGGESTIONS,
      learningCard: LEARNING,
      more: true,
    });

    // The slim strip carries only the observation and the coach line.
    expect(screen.getByTestId("coach-observation")).toHaveTextContent(
      "Four work cards sit on today.",
    );
    expect(screen.getByTestId("coach-observation")).toHaveTextContent(
      "Still the day you want?",
    );
    expect(screen.getByTestId("coach-observation-meta")).toHaveTextContent("4");
    expect(screen.getByTestId("coach-ambient")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Dismiss observation" }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("coach-suggestion")).not.toBeInTheDocument();
    expect(screen.queryByTestId("coach-learning")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Why this?" }),
    ).not.toBeInTheDocument();

    const moreButton = screen.getByRole("button", {
      name: "More from coach",
    });
    expect(moreButton).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(moreButton);

    expect(screen.getAllByTestId("coach-observation")).toHaveLength(1);
    expect(screen.getAllByTestId("coach-suggestion")).toHaveLength(2);
    expect(screen.getByTestId("coach-learning")).toBeInTheDocument();
    expect(moreButton).toHaveAttribute("aria-expanded", "true");
  });

  it("shows the same section and button labels after expanding", () => {
    renderMargin({
      layout: "mobile",
      suggestions: [...SUGGESTIONS, WEEK_SUGGESTION],
    });

    fireEvent.click(screen.getByRole("button", { name: "More from coach" }));

    expect(screen.getByTestId("coach-suggestions-today")).toHaveTextContent(
      "Add to today",
    );
    expect(screen.getByTestId("coach-suggestions-this_week")).toHaveTextContent(
      "Add to this week",
    );
    expect(
      screen.getByRole("button", {
        name: "Add to today: Write the release note",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Add to this week: Write the talk" }),
    ).toBeInTheDocument();
  });

  it("works as a standalone strip when only the observation exists", () => {
    renderMargin({ layout: "mobile", observation: OBSERVATION });

    expect(screen.getByTestId("coach-observation")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "More from coach" }),
    ).not.toBeInTheDocument();
  });
});
