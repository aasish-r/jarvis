import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { StrictMode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  BoardLearningCard,
  BoardObservation,
  BoardObserveResponse,
  BoardSuggestion,
} from "../api/coaching";
import type { BoardCard, BoardZone, WhiteboardRead } from "../types/whiteboard";
import { BoardCoachProvider } from "../components/BoardCoachContext";
import { useBoardCoach } from "../hooks/useBoardCoach";
import { ConfirmProvider, ToastProvider } from "../ui";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import "../viewComponents";

const coachApi = vi.hoisted(() => ({
  observeBoardCoach: vi.fn(),
  dismissBoardCoach: vi.fn(),
}));

vi.mock("../api/coaching", () => coachApi);

const state = vi.hoisted(() => ({
  board: null as WhiteboardRead | null,
}));

vi.mock("../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: state.board, loading: false }),
}));

// The detail modal has its own suite; here it is the write/close seam the board
// watches to re-read the coach.
vi.mock("../components/BoardTaskDetailModal", () => ({
  BoardTaskDetailModal: ({
    taskId,
    onChanged,
    onClose,
  }: {
    taskId: string;
    onChanged?: () => void;
    onClose: () => void;
  }) => (
    <div role="dialog" aria-label="Task details">
      <span>{taskId}</span>
      <button onClick={() => onChanged?.()}>report write</button>
      <button onClick={onClose}>close detail</button>
    </div>
  ),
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
  };
}

const OBSERVATION: BoardObservation = {
  signal_id: "sig-1",
  statement: "Four work cards sit on today.",
  question: "Still the day you want?",
  sample_size: 4,
  provenance: "from today's board",
};

const SUGGESTION: BoardSuggestion = {
  id: "sug-1",
  title: "Keep 'Review the migration diff' on today",
  reason: "carried 3 days",
  kind: "carried",
  section: "today",
  task_title: "Review the migration diff",
  task_id: "task-9",
};

const DISCUSS_CASES: Array<{
  label: string;
  suggestion: BoardSuggestion;
  expected: string;
}> = [
  {
    label: "carried",
    suggestion: {
      id: "sug-carried",
      title: "Decide whether it still belongs today",
      reason: "carried 3 days",
      kind: "carried",
      section: "today",
      task_title: "Review the migration diff",
      task_id: "task-carried",
    },
    expected:
      "Can we talk about \"Review the migration diff\"? It's been carried 3 days — should it stay on today's board, or go back to the backlog?",
  },
  {
    label: "quick_win",
    suggestion: {
      id: "sug-quick",
      title: "Decide whether to add a quick card",
      reason: "quick win · 10 min",
      kind: "quick_win",
      section: "today",
      task_title: "Buy stamps",
      task_id: "task-stamps",
    },
    expected:
      'Can we talk about "Buy stamps"? It looks like a quick win. Should I put it on today\'s board?',
  },
  {
    label: "stale",
    suggestion: {
      id: "sug-stale",
      title: "Decide whether to keep it",
      reason: "parked 21 days · moved 4×",
      kind: "stale",
      section: "worth_a_look",
      task_title: "Reorganise the bookshelf",
      task_id: "task-shelf",
    },
    expected:
      'Can we talk about "Reorganise the bookshelf"? It\'s been parked 21 days · moved 4× — is it still worth keeping?',
  },
  {
    label: "due_today",
    suggestion: {
      id: "sug-due",
      title: "'Post the form' is due — put it on today?",
      reason: "due 2 days ago",
      kind: "due_today",
      section: "today",
      task_title: "Post the form",
      task_id: "task-post",
    },
    expected:
      "Can we talk about \"Post the form\"? It's due 2 days ago — should I put it on today's board?",
  },
  {
    label: "due_this_week",
    suggestion: {
      id: "sug-week",
      title: "'Write the talk' is due Thursday — give it a day",
      reason: "due Thu 27 Oct",
      kind: "due_this_week",
      section: "this_week",
      task_title: "Write the talk",
      task_id: "task-talk",
    },
    expected:
      'Can we talk about "Write the talk"? It\'s due Thu 27 Oct — should I give it a day this week?',
  },
  {
    label: "fallback",
    suggestion: {
      id: "sug-fallback",
      title: "Some instruction line",
      reason: "a plain reason",
      kind: "mystery" as BoardSuggestion["kind"],
      section: "worth_a_look",
      task_title: "Some task",
      task_id: "task-mystery",
    },
    expected: 'Can we talk about "Some task"? a plain reason',
  },
];

const LEARNING: BoardLearningCard = {
  learning_id: "learn-1",
  title: "Mornings are for writing",
  lesson: "Deep work before the first meeting is the pattern that holds.",
  evidence_count: 3,
  source_date: "2026-10-18",
};

function observeResponse(
  overrides: Partial<BoardObserveResponse> = {},
): BoardObserveResponse {
  return {
    observation: null,
    ambient_line: null,
    suggestions: [],
    learning_card: null,
    more: false,
    ...overrides,
  };
}

function viewActions(
  invokeAction = vi.fn(async () => ({ status: "executed" })),
) {
  return {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  } satisfies ViewActions;
}

function renderBoard() {
  const actions = viewActions();
  const onSend = vi.fn(async () => {});
  render(
    <ConfirmProvider>
      <ToastProvider>
        <BoardCoachProvider onSend={onSend}>
          <ViewActionsProvider value={actions}>
            <ViewComponentHost componentId="tasks.whiteboard" payload={{}} />
          </ViewActionsProvider>
        </BoardCoachProvider>
      </ToastProvider>
    </ConfirmProvider>,
  );
  return { actions, onSend };
}

async function press(element: HTMLElement) {
  await act(async () => {
    fireEvent.click(element);
  });
}

describe("board coach observe", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockViewport(false);
    coachApi.observeBoardCoach.mockResolvedValue(observeResponse());
    coachApi.dismissBoardCoach.mockResolvedValue({ ok: true });
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
        card({ task_id: "2", reference: "T-1044", title: "Review the diff" }),
      ],
    });
  });

  it("observes once on board open and renders the observation in the margin", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ observation: OBSERVATION }),
    );
    renderBoard();

    const observation = await screen.findByTestId("coach-observation");
    expect(observation).toHaveTextContent("Four work cards sit on today.");
    expect(observation).toHaveTextContent("Still the day you want?");
    expect(coachApi.observeBoardCoach).toHaveBeenCalledTimes(1);
    expect(coachApi.observeBoardCoach).toHaveBeenCalledWith(
      { date: "2026-10-23", trigger: "opened" },
      expect.any(AbortSignal),
    );
  });

  it("asks the coach only once on open even after the ambient line arrives", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ ambient_line: "That makes three work items." }),
    );
    renderBoard();

    await screen.findByTestId("coach-ambient");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    const openedCalls = coachApi.observeBoardCoach.mock.calls.filter(
      ([input]) => (input as { trigger: string }).trigger === "opened",
    );
    expect(openedCalls).toHaveLength(1);
  });

  it("still presents the observation when the app is mounted in StrictMode", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ observation: OBSERVATION }),
    );
    render(
      <StrictMode>
        <ConfirmProvider>
          <ToastProvider>
            <BoardCoachProvider onSend={vi.fn(async () => {})}>
              <ViewActionsProvider value={viewActions()}>
                <ViewComponentHost
                  componentId="tasks.whiteboard"
                  payload={{}}
                />
              </ViewActionsProvider>
            </BoardCoachProvider>
          </ToastProvider>
        </ConfirmProvider>
      </StrictMode>,
    );

    expect(await screen.findByTestId("coach-observation")).toHaveTextContent(
      "Four work cards sit on today.",
    );
  });

  it("dismisses an observation through the board dismiss call", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ observation: OBSERVATION }),
    );
    renderBoard();

    await screen.findByTestId("coach-observation");
    await press(screen.getByRole("button", { name: "Dismiss observation" }));

    await waitFor(() =>
      expect(coachApi.dismissBoardCoach).toHaveBeenCalledWith("sig-1"),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("coach-observation")).not.toBeInTheDocument(),
    );
  });

  it("accepts a carried suggestion by re-dating the card to today — never by creating a card", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ suggestions: [SUGGESTION] }),
    );
    const { actions } = renderBoard();

    await screen.findByTestId("coach-suggestion");
    await press(
      screen.getByRole("button", {
        name: "Keep it today: Review the migration diff",
      }),
    );

    await waitFor(() =>
      expect(actions.invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        { task_id: "task-9", gesture: "place", zone: "today" },
      ),
    );
    // Accepting is a board gesture on the existing card: it must never call
    // tasks.create with the coach's instruction sentence as a task title.
    expect(actions.invokeAction).not.toHaveBeenCalledWith(
      "tasks.whiteboard",
      "capture",
      expect.anything(),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("coach-suggestion")).not.toBeInTheDocument(),
    );
  });

  it("accepts a quick win by putting the card on today", async () => {
    const quickWin: BoardSuggestion = {
      id: "quick-1",
      title: "Knock out 'Buy stamps' (10 min)",
      reason: "quick win · 10 min",
      kind: "quick_win",
      section: "today",
      task_title: "Buy stamps",
      task_id: "task-7",
    };
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ suggestions: [quickWin] }),
    );
    const { actions } = renderBoard();

    await screen.findByTestId("coach-suggestion");
    await press(
      screen.getByRole("button", { name: "Add to today: Buy stamps" }),
    );

    await waitFor(() =>
      expect(actions.invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        { task_id: "task-7", gesture: "place", zone: "today" },
      ),
    );
    expect(actions.invokeAction).not.toHaveBeenCalledWith(
      "tasks.whiteboard",
      "capture",
      expect.anything(),
    );
  });

  it("accepts a this-week suggestion on the card's own due date", async () => {
    const week: BoardSuggestion = {
      id: "week-1",
      title: "'Write the talk' is due Thursday — give it a day",
      reason: "due Thu 27 Oct",
      kind: "due_this_week",
      section: "this_week",
      task_title: "Write the talk",
      task_id: "task-8",
      on_date: "2026-10-27",
    };
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ suggestions: [week] }),
    );
    const { actions } = renderBoard();

    await screen.findByTestId("coach-suggestion");
    await press(
      screen.getByRole("button", { name: "Add to this week: Write the talk" }),
    );

    await waitFor(() =>
      expect(actions.invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        {
          task_id: "task-8",
          gesture: "place",
          zone: "this_week",
          on_date: "2026-10-27",
        },
      ),
    );
    expect(actions.invokeAction).not.toHaveBeenCalledWith(
      "tasks.whiteboard",
      "capture",
      expect.anything(),
    );
  });

  it("never re-offers an accepted suggestion when the board observes again", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ suggestions: [SUGGESTION] }),
    );
    renderBoard();

    await screen.findByTestId("coach-suggestion");
    await press(
      screen.getByRole("button", {
        name: "Keep it today: Review the migration diff",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("coach-suggestion")).not.toBeInTheDocument(),
    );

    // A board gesture re-observes; a stale server read repeating the accepted
    // suggestion must not bring it back.
    await press(
      screen.getByRole("button", { name: "Complete Write the spec" }),
    );
    await waitFor(() =>
      expect(coachApi.observeBoardCoach).toHaveBeenCalledTimes(2),
    );
    expect(screen.queryByTestId("coach-suggestion")).not.toBeInTheDocument();
  });

  it("offers Discuss only for decision suggestions", async () => {
    const stale: BoardSuggestion = {
      id: "stale-1",
      title: "Decide on 'Reorganise the bookshelf' — keep it or let it go",
      reason: "parked 21 days · moved 4×",
      kind: "stale",
      section: "worth_a_look",
      task_title: "Reorganise the bookshelf",
      task_id: "task-3",
    };
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ suggestions: [stale] }),
    );
    renderBoard();

    await screen.findByTestId("coach-suggestion");
    expect(
      screen.getByRole("button", {
        name: "Discuss Decide on 'Reorganise the bookshelf' — keep it or let it go",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Keep it today|Add to today/ }),
    ).not.toBeInTheDocument();
  });

  it("discusses a suggestion as a normal user turn and writes nothing", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ suggestions: [SUGGESTION] }),
    );
    const { actions, onSend } = renderBoard();

    await screen.findByTestId("coach-suggestion");
    await press(
      screen.getByRole("button", {
        name: "Discuss Keep 'Review the migration diff' on today",
      }),
    );

    expect(onSend).toHaveBeenCalledWith(
      "Can we talk about \"Review the migration diff\"? It's been carried 3 days — should it stay on today's board, or go back to the backlog?",
    );
    // Discuss never creates the card or triggers a board write.
    expect(actions.invokeAction).not.toHaveBeenCalled();
    expect(screen.getByTestId("coach-suggestion")).toBeInTheDocument();
  });

  it.each(DISCUSS_CASES)(
    "composes the $label Discuss message from the real task, not the instruction title",
    async ({ suggestion, expected }) => {
      coachApi.observeBoardCoach.mockResolvedValue(
        observeResponse({ suggestions: [suggestion] }),
      );
      const { actions, onSend } = renderBoard();

      await screen.findByTestId("coach-suggestion");
      await press(
        screen.getByRole("button", {
          name: `Discuss ${suggestion.title}`,
        }),
      );

      expect(onSend).toHaveBeenCalledWith(expected);
      // Still a normal user turn: no coach write, suggestion stays.
      expect(actions.invokeAction).not.toHaveBeenCalled();
      expect(screen.getByTestId("coach-suggestion")).toBeInTheDocument();
    },
  );

  it("renders the learning card supplied by the server", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ learning_card: LEARNING }),
    );
    renderBoard();

    const learning = await screen.findByTestId("coach-learning");
    expect(learning).toHaveTextContent("Mornings are for writing");
    expect(learning).toHaveTextContent("3");
  });

  it("observes the first cross-off once per session", async () => {
    renderBoard();

    await waitFor(() =>
      expect(coachApi.observeBoardCoach).toHaveBeenCalledWith(
        { date: "2026-10-23", trigger: "opened" },
        expect.any(AbortSignal),
      ),
    );

    await press(
      screen.getByRole("button", { name: "Complete Write the spec" }),
    );
    await press(
      screen.getByRole("button", { name: "Complete Review the diff" }),
    );

    await waitFor(() => {
      const triggers = coachApi.observeBoardCoach.mock.calls.map(
        ([input]) => (input as { trigger: string }).trigger,
      );
      expect(
        triggers.filter((trigger) => trigger === "first_cross_off"),
      ).toHaveLength(1);
    });
  });

  it("observes once per session for each qualifying trigger", async () => {
    const stale = card({
      task_id: "9",
      reference: "T-1049",
      title: "Parked thing",
      zone: "someday",
      deferred_count: 4,
    });
    function Harness() {
      const coach = useBoardCoach({
        board: state.board,
        componentId: "tasks.whiteboard",
        actions: undefined,
      });
      return (
        <div>
          <button onClick={() => coach.notifyCardAdded()}>card added</button>
          <button onClick={() => coach.notifyCrossedOff()}>crossed off</button>
          <button onClick={() => coach.notifyPulledToToday(stale, [stale])}>
            stale pulled
          </button>
          <button
            onClick={() =>
              coach.notifyOvercommitted([
                card({ task_id: "a", title: "A" }),
                card({ task_id: "b", title: "B" }),
                card({ task_id: "c", title: "C" }),
              ])
            }
          >
            overcommitted
          </button>
        </div>
      );
    }

    render(
      <ConfirmProvider>
        <ToastProvider>
          <BoardCoachProvider onSend={vi.fn(async () => {})}>
            <Harness />
          </BoardCoachProvider>
        </ToastProvider>
      </ConfirmProvider>,
    );

    await waitFor(() => expect(coachApi.observeBoardCoach).toHaveBeenCalled());
    await press(screen.getByRole("button", { name: "card added" }));
    await press(screen.getByRole("button", { name: "card added" }));
    await press(screen.getByRole("button", { name: "crossed off" }));
    await press(screen.getByRole("button", { name: "crossed off" }));
    await press(screen.getByRole("button", { name: "stale pulled" }));
    await press(screen.getByRole("button", { name: "stale pulled" }));
    await press(screen.getByRole("button", { name: "overcommitted" }));
    await press(screen.getByRole("button", { name: "overcommitted" }));

    const triggers = coachApi.observeBoardCoach.mock.calls.map(
      ([input]) => (input as { trigger: string }).trigger,
    );
    for (const trigger of [
      "opened",
      "card_added",
      "first_cross_off",
      "stale_pulled",
      "overcommitted",
    ]) {
      expect(triggers.filter((value) => value === trigger)).toHaveLength(1);
    }
  });
});

/**
 * The direct-hook seam for refresh: the board's own wiring is covered below,
 * this only proves the `board_changed` state rules without a board gesture.
 */
function RefreshHarness() {
  const coach = useBoardCoach({
    board: state.board,
    componentId: "tasks.whiteboard",
    actions: {
      board_update: { capability: "tasks.board_update", label: "Move card" },
    },
  });
  return (
    <div>
      <button onClick={() => void coach.refresh("task-9")}>
        refresh changed
      </button>
      <button onClick={() => void coach.refresh()}>refresh plain</button>
      <button onClick={() => void coach.acceptSuggestion(SUGGESTION)}>
        accept suggestion
      </button>
      {coach.observation ? (
        <p data-testid="harness-observation">{coach.observation.statement}</p>
      ) : null}
      {coach.ambientLine ? (
        <p data-testid="harness-ambient">{coach.ambientLine}</p>
      ) : null}
      {coach.suggestions.map((suggestion) => (
        <p key={suggestion.id} data-testid="harness-suggestion">
          {suggestion.title}
        </p>
      ))}
      {coach.learningCard ? (
        <p data-testid="harness-learning">{coach.learningCard.learning_id}</p>
      ) : null}
    </div>
  );
}

function renderRefreshHarness() {
  render(
    <ConfirmProvider>
      <ToastProvider>
        <BoardCoachProvider onSend={vi.fn(async () => {})}>
          <ViewActionsProvider value={viewActions()}>
            <RefreshHarness />
          </ViewActionsProvider>
        </BoardCoachProvider>
      </ToastProvider>
    </ConfirmProvider>,
  );
}

function observedTriggers(): string[] {
  return coachApi.observeBoardCoach.mock.calls.map(
    ([input]) => (input as { trigger: string }).trigger,
  );
}

describe("board coach refresh after a task write", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockViewport(false);
    coachApi.dismissBoardCoach.mockResolvedValue({ ok: true });
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
  });

  it("posts board_changed and may re-read many times in one session", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(observeResponse());
    renderRefreshHarness();
    await waitFor(() =>
      expect(coachApi.observeBoardCoach).toHaveBeenCalledTimes(1),
    );

    await press(screen.getByRole("button", { name: "refresh changed" }));
    await press(screen.getByRole("button", { name: "refresh changed" }));

    await waitFor(() =>
      expect(
        observedTriggers().filter((trigger) => trigger === "board_changed"),
      ).toHaveLength(2),
    );
    expect(coachApi.observeBoardCoach).toHaveBeenCalledWith(
      { date: "2026-10-23", trigger: "board_changed" },
      expect.any(AbortSignal),
    );
  });

  it("replaces the suggestion set with the post-write read", async () => {
    const nextSuggestion: BoardSuggestion = {
      ...SUGGESTION,
      id: "sug-2",
      title: "Schedule 'Review the diff' for tomorrow",
      task_id: "task-10",
    };
    coachApi.observeBoardCoach.mockImplementation(
      async (input: { trigger: string }) =>
        input.trigger === "board_changed"
          ? observeResponse({ suggestions: [nextSuggestion] })
          : observeResponse({ suggestions: [SUGGESTION] }),
    );
    renderRefreshHarness();
    expect(await screen.findByText(SUGGESTION.title)).toBeInTheDocument();

    await press(screen.getByRole("button", { name: "refresh changed" }));

    expect(await screen.findByText(nextSuggestion.title)).toBeInTheDocument();
    expect(screen.queryByText(SUGGESTION.title)).not.toBeInTheDocument();
  });

  it("empties the margin when the post-write read has no suggestions", async () => {
    coachApi.observeBoardCoach.mockImplementation(
      async (input: { trigger: string }) =>
        input.trigger === "board_changed"
          ? observeResponse()
          : observeResponse({ suggestions: [SUGGESTION] }),
    );
    renderRefreshHarness();
    expect(await screen.findByText(SUGGESTION.title)).toBeInTheDocument();

    await press(screen.getByRole("button", { name: "refresh changed" }));

    await waitFor(() =>
      expect(screen.queryByText(SUGGESTION.title)).not.toBeInTheDocument(),
    );
    expect(screen.queryAllByTestId("harness-suggestion")).toHaveLength(0);
  });

  it("drops an observation about the card that just changed", async () => {
    coachApi.observeBoardCoach.mockImplementation(
      async (input: { trigger: string }) =>
        input.trigger === "board_changed"
          ? observeResponse({ ambient_line: "Fresh read." })
          : observeResponse({
              observation: { ...OBSERVATION, subject_task_id: "task-9" },
            }),
    );
    renderRefreshHarness();
    expect(await screen.findByTestId("harness-observation")).toHaveTextContent(
      OBSERVATION.statement,
    );

    await press(screen.getByRole("button", { name: "refresh changed" }));

    // The ambient line proves the post-write read landed before we judge the note.
    expect(await screen.findByTestId("harness-ambient")).toHaveTextContent(
      "Fresh read.",
    );
    expect(screen.queryByTestId("harness-observation")).not.toBeInTheDocument();
  });

  it("keeps an observation about a different card", async () => {
    coachApi.observeBoardCoach.mockImplementation(
      async (input: { trigger: string }) =>
        input.trigger === "board_changed"
          ? observeResponse({ ambient_line: "Fresh read." })
          : observeResponse({
              observation: { ...OBSERVATION, subject_task_id: "task-other" },
            }),
    );
    renderRefreshHarness();
    expect(await screen.findByTestId("harness-observation")).toHaveTextContent(
      OBSERVATION.statement,
    );

    await press(screen.getByRole("button", { name: "refresh changed" }));

    expect(await screen.findByTestId("harness-ambient")).toHaveTextContent(
      "Fresh read.",
    );
    expect(screen.getByTestId("harness-observation")).toHaveTextContent(
      OBSERVATION.statement,
    );
  });

  it("keeps an accepted suggestion suppressed across a refresh", async () => {
    coachApi.observeBoardCoach.mockImplementation(
      async (input: { trigger: string }) =>
        input.trigger === "board_changed"
          ? observeResponse({
              suggestions: [SUGGESTION],
              ambient_line: "Fresh read.",
            })
          : observeResponse({ suggestions: [SUGGESTION] }),
    );
    renderRefreshHarness();
    expect(await screen.findByText(SUGGESTION.title)).toBeInTheDocument();

    await press(screen.getByRole("button", { name: "accept suggestion" }));
    await waitFor(() =>
      expect(screen.queryByText(SUGGESTION.title)).not.toBeInTheDocument(),
    );

    await press(screen.getByRole("button", { name: "refresh changed" }));

    expect(await screen.findByTestId("harness-ambient")).toHaveTextContent(
      "Fresh read.",
    );
    expect(screen.queryByText(SUGGESTION.title)).not.toBeInTheDocument();
    expect(screen.queryAllByTestId("harness-suggestion")).toHaveLength(0);
  });

  it("clears a learning card the post-write read dropped", async () => {
    // Archiving a learning from its board modal is a write the margin reflects:
    // the re-read comes back without a card, and the stale one must leave.
    coachApi.observeBoardCoach.mockImplementation(
      async (input: { trigger: string }) =>
        input.trigger === "board_changed"
          ? observeResponse({ ambient_line: "Fresh read." })
          : observeResponse({ learning_card: LEARNING }),
    );
    renderRefreshHarness();
    expect(await screen.findByTestId("harness-learning")).toHaveTextContent(
      LEARNING.learning_id,
    );

    await press(screen.getByRole("button", { name: "refresh plain" }));

    expect(await screen.findByTestId("harness-ambient")).toHaveTextContent(
      "Fresh read.",
    );
    expect(screen.queryByTestId("harness-learning")).not.toBeInTheDocument();
  });

  it("does nothing when the coach channel is absent", async () => {
    function UnshelledHarness() {
      const coach = useBoardCoach({ board: state.board });
      return (
        <button onClick={() => void coach.refresh("task-9")}>refresh</button>
      );
    }

    render(
      <ToastProvider>
        <UnshelledHarness />
      </ToastProvider>,
    );

    await press(screen.getByRole("button", { name: "refresh" }));
    expect(coachApi.observeBoardCoach).not.toHaveBeenCalled();
  });
});

describe("board coach re-read after the detail closes", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockViewport(false);
    coachApi.observeBoardCoach.mockResolvedValue(observeResponse());
    coachApi.dismissBoardCoach.mockResolvedValue({ ok: true });
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
  });

  it("asks the coach once after writes in the detail, when the card closes", async () => {
    renderBoard();
    await waitFor(() =>
      expect(coachApi.observeBoardCoach).toHaveBeenCalledTimes(1),
    );

    await press(screen.getByText("Write the spec"));
    expect(
      screen.getByRole("dialog", { name: "Task details" }),
    ).toHaveTextContent("1");

    // Two writes in one visit still add up to one re-read.
    await press(screen.getByRole("button", { name: "report write" }));
    await press(screen.getByRole("button", { name: "report write" }));
    await press(screen.getByRole("button", { name: "close detail" }));

    await waitFor(() =>
      expect(
        observedTriggers().filter((trigger) => trigger === "board_changed"),
      ).toHaveLength(1),
    );
    expect(coachApi.observeBoardCoach).toHaveBeenCalledWith(
      { date: "2026-10-23", trigger: "board_changed" },
      expect.any(AbortSignal),
    );
  });

  it("does not re-read when the detail closes without a write", async () => {
    renderBoard();
    await waitFor(() =>
      expect(coachApi.observeBoardCoach).toHaveBeenCalledTimes(1),
    );

    await press(screen.getByText("Write the spec"));
    await press(screen.getByRole("button", { name: "close detail" }));

    expect(observedTriggers()).not.toContain("board_changed");
  });
});
