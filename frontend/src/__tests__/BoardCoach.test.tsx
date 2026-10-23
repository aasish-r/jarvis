import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  BoardLearningCard,
  BoardObservation,
  BoardObserveResponse,
  BoardSuggestion,
} from "../api/coaching";
import type { BoardCard, BoardZone, WhiteboardRead } from "../types/whiteboard";
import type { ConversationState } from "../components/useConversationSpine";
import { ConversationSpineContext } from "../components/useConversationSpine";
import { AssistantConversation } from "../components/AssistantConversation";
import {
  BoardCoachProvider,
  useBoardCoachChannel,
} from "../components/BoardCoachContext";
import { useBoardCoach } from "../hooks/useBoardCoach";
import { ToastProvider } from "../ui";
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
  title: "Write the release note",
  reason: "Small and already on the board.",
};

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
    <ToastProvider>
      <BoardCoachProvider onSend={onSend}>
        <ViewActionsProvider value={actions}>
          <ViewComponentHost componentId="tasks.whiteboard" payload={{}} />
        </ViewActionsProvider>
      </BoardCoachProvider>
    </ToastProvider>,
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
        <ToastProvider>
          <BoardCoachProvider onSend={vi.fn(async () => {})}>
            <ViewActionsProvider value={viewActions()}>
              <ViewComponentHost componentId="tasks.whiteboard" payload={{}} />
            </ViewActionsProvider>
          </BoardCoachProvider>
        </ToastProvider>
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

  it("accepts a suggestion through the board's capture action", async () => {
    coachApi.observeBoardCoach.mockResolvedValue(
      observeResponse({ suggestions: [SUGGESTION] }),
    );
    const { actions } = renderBoard();

    await screen.findByTestId("coach-suggestion");
    await press(
      screen.getByRole("button", {
        name: "Accept Write the release note",
      }),
    );

    await waitFor(() =>
      expect(actions.invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "capture",
        { title: "Write the release note" },
      ),
    );
    // Accepting is a normal tasks.create; the coach writes nothing itself.
    await waitFor(() =>
      expect(screen.queryByTestId("coach-suggestion")).not.toBeInTheDocument(),
    );
  });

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
    let coach: ReturnType<typeof useBoardCoach> | null = null;

    function Harness() {
      coach = useBoardCoach({
        board: state.board,
        componentId: "tasks.whiteboard",
        actions: undefined,
      });
      return (
        <div>
          <button onClick={() => coach!.notifyCardAdded()}>card added</button>
          <button onClick={() => coach!.notifyCrossedOff()}>crossed off</button>
          <button onClick={() => coach!.notifyPulledToToday(stale, [stale])}>
            stale pulled
          </button>
          <button
            onClick={() =>
              coach!.notifyOvercommitted([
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
      <ToastProvider>
        <BoardCoachProvider onSend={vi.fn(async () => {})}>
          <Harness />
        </BoardCoachProvider>
      </ToastProvider>,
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

describe("ephemeral coach channel", () => {
  const send = vi.fn(async () => {});

  function conversationWithMessages(): ConversationState {
    return {
      conversation: {
        id: "conversation",
        status: "active",
        messages: [
          {
            id: "m1",
            role: "assistant",
            content: "Here are your tasks.",
            created_at: "2026-10-23T09:00:00Z",
          },
        ],
      },
      loading: false,
      pendingUser: null,
      streamingText: "",
      thinking: false,
      error: null,
      isStreaming: false,
      liveConfirmations: [],
      panelSet: [],
      idleViews: [],
      send,
      clear: vi.fn(async () => {}),
      startSessionResolution: vi.fn(),
      approvePending: vi.fn(async () => {}),
      rejectPending: vi.fn(async () => {}),
      undoAction: vi.fn(async () => {}),
      invokeAction: vi.fn(async () => ({ status: "executed" })),
    } as unknown as ConversationState;
  }

  function AmbientSetter() {
    const channel = useBoardCoachChannel();
    return (
      <button
        onClick={() => channel.setAmbientLine("That makes three work items.")}
      >
        set ambient
      </button>
    );
  }

  function renderConversation() {
    return render(
      <MemoryRouter>
        <ToastProvider>
          <BoardCoachProvider onSend={send}>
            <ConversationSpineContext.Provider
              value={conversationWithMessages()}
            >
              <AmbientSetter />
              <AssistantConversation />
            </ConversationSpineContext.Provider>
          </BoardCoachProvider>
        </ToastProvider>
      </MemoryRouter>,
    );
  }

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders the ambient line as an ephemeral Coach bubble, not a real message", async () => {
    renderConversation();

    expect(screen.getByText("Here are your tasks.")).toBeInTheDocument();
    await press(screen.getByRole("button", { name: "set ambient" }));

    const bubble = await screen.findByTestId("coach-bubble");
    expect(bubble).toHaveTextContent("That makes three work items.");
    expect(bubble).toHaveTextContent("Coach");
  });

  it("forgets the coach bubble on a fresh mount (nothing persisted)", async () => {
    const first = renderConversation();
    await press(screen.getByRole("button", { name: "set ambient" }));
    expect(await screen.findByTestId("coach-bubble")).toBeInTheDocument();

    first.unmount();
    renderConversation();

    expect(screen.queryByTestId("coach-bubble")).not.toBeInTheDocument();
  });

  it("replies in chat as a normal user turn and clears the bubble", async () => {
    renderConversation();
    await press(screen.getByRole("button", { name: "set ambient" }));
    await screen.findByTestId("coach-bubble");

    await press(screen.getByRole("button", { name: "Reply in chat" }));

    expect(send).toHaveBeenCalledWith("That makes three work items.");
    await waitFor(() =>
      expect(screen.queryByTestId("coach-bubble")).not.toBeInTheDocument(),
    );
  });
});
