import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";
import { useRevealConversation } from "../components/conversationReveal";
import { ConfirmProvider, ToastProvider } from "../ui";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import "../viewComponents";

const mockedConversation = vi.hoisted(() => ({
  panelSet: [] as {
    component_id: string;
    title: string;
    params: Record<string, unknown>;
  }[],
  invokeAction: vi.fn(),
  messages: [] as unknown[],
  loading: false,
}));

vi.mock("../hooks/useConversation", async () => {
  const { useState } = await import("react");
  return {
    useConversation: () => {
      // Mirrors the real hook: a staged write's confirmation View Reference
      // joins the transcript (never the Panel Set); other views replace it.
      const [livePanelSet, setLivePanelSet] = useState<
        typeof mockedConversation.panelSet | null
      >(null);
      const [unsavedConfirmations, setUnsaved] = useState<
        typeof mockedConversation.panelSet
      >([]);
      return {
        conversation: {
          id: "conversation",
          status: "active",
          messages: mockedConversation.messages,
        },
        loading: mockedConversation.loading,
        unsavedConfirmations,
        awaitingApproval:
          unsavedConfirmations.length +
          (
            mockedConversation.messages as {
              view_references?: { params: { status?: string } }[];
            }[]
          )
            .flatMap((message) => message.view_references ?? [])
            .filter((view) => view.params.status === "pending").length,
        pendingUser: null,
        streamingText: "",
        thinking: false,
        error: null,
        isStreaming: false,
        panelSet: livePanelSet ?? mockedConversation.panelSet,
        // A Pane Jarvis opened this session has a newer sequence than the
        // parked start (0); a persisted one from a reload stays parked.
        paneSeq: livePanelSet
          ? 2
          : mockedConversation.panelSet.length > 0
            ? 1
            : 0,
        send: vi.fn(),
        clear: vi.fn(),
        startSuggestionReview: vi.fn(),
        approvePending: vi.fn(),
        rejectPending: vi.fn(),
        undoAction: vi.fn(),
        invokeAction: async (
          componentId: string,
          actionId: string,
          params: Record<string, unknown>,
        ) => {
          const result = await mockedConversation.invokeAction(
            componentId,
            actionId,
            params,
          );
          const views: typeof mockedConversation.panelSet = result?.views ?? [];
          const asked = views.filter(
            (view) => view.component_id === "assistant.confirmation",
          );
          if (asked.length) setUnsaved((current) => [...current, ...asked]);
          if (views.length > asked.length)
            setLivePanelSet(
              views.filter(
                (view) => view.component_id !== "assistant.confirmation",
              ),
            );
          return result;
        },
      };
    },
  };
});

const mockedWhiteboard = vi.hoisted(() => ({
  board: {
    date: "2026-10-23",
    order_mode: "coach" as const,
    zones: { today: [], this_week: [], someday: [], crossed_off: [] },
    counts: { today: 0, this_week: 0, someday: 0, crossed_off: 0 },
  },
}));

vi.mock("../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: mockedWhiteboard.board, loading: false }),
}));

// Home's own data hooks answer quietly here; the Home page has its own suite.
vi.mock("../hooks/useSettings", () => ({
  useSettings: () => ({ settings: null, loading: false }),
}));
vi.mock("../hooks/useFinance", () => ({
  useFinanceBills: () => ({ data: [] }),
}));
vi.mock("../hooks/useDayPlan", () => ({
  useDayPlan: () => ({ dayPlan: undefined }),
}));
vi.mock("../hooks/useOpenTasks", () => ({
  useOpenTasks: () => ({ tasks: [], loading: false, error: null }),
}));
vi.mock("../hooks/useBoardCoach", () => ({
  useBoardCoach: () => ({
    ambientLine: null,
    suggestions: [],
    acceptSuggestion: vi.fn(),
    discussSuggestion: vi.fn(),
    refresh: vi.fn(),
  }),
}));

/** The shell switches layout on this query; tests run at desktop width. */
function mockDesktopViewport() {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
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

function mockMobileViewportForConfirmation() {
  mockMobileViewport();
}

function collapseRail() {
  fireEvent.click(
    screen.getByRole("button", { name: "Collapse conversation" }),
  );
}

/** The phone layout: the `max-width: 767px` query matches (the home Drawer). */
function mockMobileViewport() {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("max-width"),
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

vi.mock("../components/BellDropdown", () => ({
  BellDropdown: ({
    onOpenConversation,
  }: {
    onOpenConversation?: () => void;
  }) => (
    <div data-testid="bell">
      <button onClick={onOpenConversation}>open-review</button>
    </div>
  ),
}));

vi.mock("../components/TopNav", () => ({
  TopNav: ({
    bellSlot,
    onOpenConversation,
    onHome,
  }: {
    bellSlot?: React.ReactNode;
    onOpenConversation?: () => void;
    onHome?: () => void;
  }) => (
    <header data-testid="topnav">
      {bellSlot}
      <button onClick={onHome}>press-home</button>
      {onOpenConversation && (
        <button onClick={onOpenConversation}>menu-jarvis</button>
      )}
    </header>
  ),
}));

function RevealButton() {
  const reveal = useRevealConversation();
  return <button onClick={reveal}>reveal-conversation</button>;
}

function NavHarness() {
  const navigate = useNavigate();
  const location = useLocation();
  return (
    <div>
      <span data-testid="loc-path">{location.pathname}</span>
      <span data-testid="loc-key">{location.key}</span>
      <button onClick={() => navigate("/goals")}>Open goals</button>
      <button onClick={() => navigate("/settings/coach")}>
        Open settings coach
      </button>
      <button onClick={() => navigate("/")}>Open home</button>
      <button onClick={() => navigate(-1)}>Go back</button>
    </div>
  );
}

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

function shellTree(initialEntry: string) {
  return (
    <QueryClientProvider client={queryClient}>
      <ConfirmProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[initialEntry]}>
            <NavHarness />
            <Routes>
              <Route
                path="/"
                element={<AppShell userName="Test User" onLogout={vi.fn()} />}
              >
                <Route index element={<div>Home</div>} />
                <Route
                  path="goals"
                  element={
                    <div>
                      Goals workspace
                      <RevealButton />
                    </div>
                  }
                />
                <Route
                  path="settings/:section"
                  element={<div>Settings workspace</div>}
                />
              </Route>
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </ConfirmProvider>
    </QueryClientProvider>
  );
}

function renderShell(initialEntry: string) {
  return render(shellTree(initialEntry));
}

/** The Goals Workspace with a real goal card, its Conversation open. */
function renderGoalsWorkspace() {
  return render(
    <QueryClientProvider client={queryClient}>
      <ConfirmProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={["/goals"]}>
            <NavHarness />
            <Routes>
              <Route
                path="/"
                element={<AppShell userName="Test User" onLogout={vi.fn()} />}
              >
                <Route index element={<div>Home</div>} />
                <Route
                  path="goals"
                  element={
                    <ViewComponentHost
                      componentId="goals.list"
                      payload={{
                        goals: [{ id: "g1", name: "Run", status: "active" }],
                      }}
                    />
                  }
                />
              </Route>
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </ConfirmProvider>
    </QueryClientProvider>,
  );
}

describe("AppShell", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockDesktopViewport();
    window.localStorage.clear();
    mockedConversation.panelSet = [];
    mockedConversation.messages = [];
  });

  it("keeps the Conversation present alongside a workspace route", () => {
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={["/goals"]}>
            <Routes>
              <Route
                path="/"
                element={<AppShell userName="Test User" onLogout={vi.fn()} />}
              >
                <Route path="goals" element={<div>Goals page</div>} />
              </Route>
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    );

    expect(screen.getByText("Goals page")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
  });

  it("keeps the Conversation present on nested workspace routes", () => {
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={["/health/access"]}>
            <Routes>
              <Route
                path="/"
                element={<AppShell userName="Test User" onLogout={vi.fn()} />}
              >
                <Route
                  path="health/access"
                  element={<div>Health access page</div>}
                />
              </Route>
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    );

    expect(screen.getByText("Health access page")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
    collapseRail();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();
  });

  it("shows Home screen 1 when no Pane is open, with no day line", () => {
    renderShell("/");

    expect(
      screen.getByRole("heading", { name: "Today · Friday 23 October" }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("view-panel")).not.toBeInTheDocument();
    expect(screen.queryByTestId("pane-chip")).not.toBeInTheDocument();
    expect(screen.queryByTestId("coaching-day-line")).not.toBeInTheDocument();
  });

  it("leaves a Pane behind a chip when Home is pressed, and the chip brings it back", () => {
    mockedConversation.panelSet = [
      { component_id: "tasks.list", title: "Task list", params: { tasks: [] } },
    ];
    renderShell("/");
    expect(screen.getByTestId("view-panel")).toBeInTheDocument();

    fireEvent.click(screen.getByText("press-home"));

    expect(screen.queryByTestId("view-panel")).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Today · Friday 23 October" }),
    ).toBeInTheDocument();
    const chip = screen.getByTestId("pane-chip");
    expect(chip).toHaveTextContent("Jarvis is showing: Task list ›");

    fireEvent.click(chip);

    expect(screen.getByTestId("view-panel")).toBeInTheDocument();
    expect(screen.queryByTestId("pane-chip")).not.toBeInTheDocument();
  });

  it("shows a saved confirmation once, in the Conversation, not in the Side Panel", () => {
    mockedConversation.messages = [
      {
        id: "m1",
        role: "assistant",
        content: "Shall I delete it?",
        created_at: "2026-10-23T10:00:00Z",
        view_references: [
          {
            component_id: "assistant.confirmation",
            title: "Confirm action",
            params: {
              pending_action_id: "pending",
              summary: "Delete this task",
              status: "pending",
            },
          },
        ],
      },
    ];
    renderShell("/");

    expect(screen.getAllByTestId("confirmation-card")).toHaveLength(1);
    expect(screen.getByTestId("conversation-transcript")).toContainElement(
      screen.getByTestId("confirmation-card"),
    );
  });

  it("lands on the Workspace with the Conversation open when a module route is deep-linked", () => {
    renderShell("/goals");

    expect(screen.getByText("Goals workspace")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Expand conversation" }),
    ).not.toBeInTheDocument();
  });

  it("lands on a mobile Workspace collapsed so the Conversation does not cover it", () => {
    mockMobileViewport();
    renderShell("/goals");

    expect(screen.getByText("Goals workspace")).toBeInTheDocument();
    expect(screen.queryByLabelText("Message Jarvis")).not.toBeInTheDocument();
  });

  it("opens a Workspace via the URL and Back closes it", () => {
    renderShell("/");

    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
    expect(screen.queryByText("Goals workspace")).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Open goals"));

    expect(screen.getByText("Goals workspace")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Go back"));

    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
    expect(screen.queryByText("Goals workspace")).not.toBeInTheDocument();
  });

  it("keeps the rail collapsed across pages and Back/forward", () => {
    renderShell("/");

    fireEvent.click(screen.getByText("Open goals"));
    collapseRail();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();

    fireEvent.click(screen.getByText("Open home"));
    expect(screen.queryByText("Goals workspace")).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Go back"));

    expect(screen.getByText("Goals workspace")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();
  });

  it("keeps the Conversation collapsed while moving between Settings sections", () => {
    // #556: each section is its own history entry, but they are one page.
    renderShell("/settings/you");
    collapseRail();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();

    fireEvent.click(screen.getByText("Open settings coach"));

    expect(screen.getByTestId("loc-path")).toHaveTextContent("/settings/coach");
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();
  });

  it("asks a staged write's confirmation in the Conversation without leaving the Workspace", async () => {
    // The confirmation is the Assistant's question, so it appears in the
    // Conversation on whatever route the owner is on (#531). Delete is a soft
    // delete with Undo now, so a status change is the staged write here.
    mockedConversation.invokeAction.mockResolvedValue({
      status: "pending",
      pending_action_id: "p1",
      views: [
        {
          component_id: "assistant.confirmation",
          title: "Confirm action",
          params: { pending_action_id: "p1", summary: "Deactivate goal Run" },
        },
      ],
    });
    renderGoalsWorkspace();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    expect(await screen.findByTestId("confirmation-card")).toHaveTextContent(
      "Deactivate goal Run",
    );
    expect(screen.getByTestId("conversation-transcript")).toContainElement(
      screen.getByTestId("confirmation-card"),
    );
    expect(screen.getByTestId("loc-path")).toHaveTextContent("/goals");
    expect(screen.getByText("Run")).toBeInTheDocument();
  });

  it("opens a collapsed Conversation when a confirmation is staged", async () => {
    mockedConversation.invokeAction.mockResolvedValue({
      status: "pending",
      pending_action_id: "p1",
      views: [
        {
          component_id: "assistant.confirmation",
          title: "Confirm action",
          params: { pending_action_id: "p1", summary: "Deactivate goal Run" },
        },
      ],
    });
    renderGoalsWorkspace();
    collapseRail();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    await waitFor(() =>
      expect(screen.getByTestId("confirmation-card")).toBeVisible(),
    );
    expect(screen.getByTestId("loc-path")).toHaveTextContent("/goals");
  });

  it("marks the collapsed rail while a confirmation waits, and does not open for one already waiting at load", () => {
    mockedConversation.messages = [
      {
        id: "m1",
        role: "assistant",
        content: "Shall I delete it?",
        created_at: "2026-10-23T10:00:00Z",
        view_references: [
          {
            component_id: "assistant.confirmation",
            title: "Confirm action",
            params: {
              pending_action_id: "pending",
              summary: "Delete this task",
              status: "pending",
            },
          },
        ],
      },
    ];
    renderShell("/");
    // Waiting at load is the baseline: the rail keeps the owner's choice.
    collapseRail();

    expect(screen.getByTestId("rail-attention-dot")).toHaveAccessibleName(
      "Waiting for your approval",
    );
  });

  it("shows a confirmation staged from a Workspace in the phone Drawer", async () => {
    mockMobileViewportForConfirmation();
    mockedConversation.invokeAction.mockResolvedValue({
      status: "pending",
      pending_action_id: "p1",
      views: [
        {
          component_id: "assistant.confirmation",
          title: "Confirm action",
          params: { pending_action_id: "p1", summary: "Deactivate goal Run" },
        },
      ],
    });
    renderGoalsWorkspace();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    const drawer = await screen.findByTestId("mobile-conversation-drawer");
    expect(
      await within(drawer).findByTestId("confirmation-card"),
    ).toHaveTextContent("Deactivate goal Run");
  });

  it("keeps the Workspace when a write applies without a confirmation", async () => {
    mockedConversation.invokeAction.mockResolvedValue({
      status: "executed",
      views: [],
    });
    renderGoalsWorkspace();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    expect(await screen.findByText("Activate")).toBeInTheDocument();
    expect(screen.getByTestId("loc-path")).toHaveTextContent("/goals");
  });

  it("toggles the Conversation without adding it to history", () => {
    renderShell("/");

    const pathBefore = screen.getByTestId("loc-path").textContent;
    const keyBefore = screen.getByTestId("loc-key").textContent;

    collapseRail();

    expect(
      screen.getByRole("button", { name: "Expand conversation" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("loc-path").textContent).toBe(pathBefore);
    expect(screen.getByTestId("loc-key").textContent).toBe(keyBefore);
  });

  it("renders every view in the Panel Set, in order", () => {
    mockedConversation.panelSet = [
      { component_id: "tasks.list", title: "Task list", params: { tasks: [] } },
      { component_id: "goals.list", title: "Goal list", params: { goals: [] } },
    ];
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={["/"]}>
            <Routes>
              <Route
                path="/"
                element={<AppShell userName="Test User" onLogout={vi.fn()} />}
              >
                <Route index element={<div />} />
              </Route>
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    );

    const panels = screen.getAllByTestId("view-panel");
    expect(panels).toHaveLength(2);
    expect(panels[0]).toHaveAttribute("data-component-id", "tasks.list");
    expect(panels[1]).toHaveAttribute("data-component-id", "goals.list");
  });

  it("keeps the Workspace in the right zone even when a Panel Set exists", () => {
    mockedConversation.panelSet = [
      { component_id: "tasks.list", title: "Task list", params: { tasks: [] } },
    ];
    renderShell("/goals");

    expect(screen.getByText("Goals workspace")).toBeInTheDocument();
    expect(screen.queryByTestId("view-panel")).not.toBeInTheDocument();
  });

  it("expands a collapsed home Conversation when a suggestion review opens", () => {
    renderShell("/");

    collapseRail();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "open-review" }));

    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
  });

  it("keeps the home Conversation expanded for a review opened from a workspace", () => {
    renderShell("/goals");
    collapseRail();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "open-review" }));
    fireEvent.click(screen.getByText("Open home"));

    expect(screen.getByTestId("loc-path").textContent).toBe("/");
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
  });

  it("opens the mobile Conversation drawer when a suggestion review opens", () => {
    mockMobileViewport();
    renderShell("/");

    expect(
      screen.queryByTestId("mobile-conversation-drawer"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "open-review" }));

    expect(
      screen.getByTestId("mobile-conversation-drawer"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
  });

  it("expands the Conversation on a Workspace route when it is revealed", () => {
    renderShell("/goals");
    collapseRail();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();
    expect(
      screen.getByRole("button", { name: "Expand conversation" }),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "reveal-conversation" }),
    );

    expect(screen.getByTestId("loc-path").textContent).toBe("/goals");
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Expand conversation" }),
    ).not.toBeInTheDocument();
  });

  it("collapses to a slim strip and restores the full rail with the draft intact", () => {
    renderShell("/");
    fireEvent.change(screen.getByLabelText("Message Jarvis"), {
      target: { value: "half-written thought" },
    });

    collapseRail();

    expect(screen.getByTestId("conversation-strip")).toHaveTextContent("J");
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Collapse conversation" }),
    ).not.toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Expand conversation" }),
    );

    expect(screen.getByLabelText("Message Jarvis")).toBeVisible();
    expect(screen.getByLabelText("Message Jarvis")).toHaveValue(
      "half-written thought",
    );
    expect(screen.queryByTestId("conversation-strip")).not.toBeInTheDocument();
  });

  it("names Ctrl+. in the collapse and expand tooltips", () => {
    renderShell("/");

    expect(
      screen.getByRole("button", { name: "Collapse conversation" }),
    ).toHaveAttribute("title", expect.stringContaining("Ctrl+."));
    collapseRail();
    expect(
      screen.getByRole("button", { name: "Expand conversation" }),
    ).toHaveAttribute("title", expect.stringContaining("Ctrl+."));
  });

  it("toggles the rail with Ctrl+. on any page, including while typing", () => {
    renderShell("/goals");
    const box = screen.getByLabelText("Message Jarvis");
    box.focus();

    fireEvent.keyDown(box, { key: ".", ctrlKey: true });
    expect(screen.getByTestId("conversation-strip")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();

    fireEvent.keyDown(document.body, { key: ".", ctrlKey: true });
    expect(screen.queryByTestId("conversation-strip")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).toBeVisible();

    // A bare "." types a full stop and is not a shortcut.
    fireEvent.keyDown(box, { key: "." });
    expect(screen.queryByTestId("conversation-strip")).not.toBeInTheDocument();
  });

  it("remembers the collapsed rail across a reload on desktop", () => {
    const first = renderShell("/");
    collapseRail();
    expect(window.localStorage.getItem("jarvis.railOpen")).toBe("false");
    first.unmount();

    renderShell("/");

    expect(screen.getByTestId("conversation-strip")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).not.toBeVisible();
  });

  it("shows the unread dot on the strip when a reply arrives while collapsed", async () => {
    const view = renderShell("/");
    collapseRail();
    expect(screen.queryByTestId("rail-unread-dot")).not.toBeInTheDocument();

    mockedConversation.messages = [
      { id: "m1", role: "assistant", content: "Hello", actions: [] },
    ];
    view.rerender(shellTree("/"));

    expect(await screen.findByTestId("rail-unread-dot")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Expand conversation" }),
    );
    expect(screen.queryByTestId("rail-unread-dot")).not.toBeInTheDocument();
  });

  it("opens the Conversation Drawer from the top bar menu below md, and Ctrl+. works there", () => {
    mockMobileViewport();
    renderShell("/goals");
    expect(
      screen.queryByTestId("mobile-conversation-drawer"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "menu-jarvis" }));
    expect(
      screen.getByTestId("mobile-conversation-drawer"),
    ).toBeInTheDocument();

    fireEvent.keyDown(document.body, { key: ".", ctrlKey: true });
    expect(
      screen.queryByTestId("mobile-conversation-drawer"),
    ).not.toBeInTheDocument();
    // The phone never stores the choice for the desktop layout.
    expect(window.localStorage.getItem("jarvis.railOpen")).toBeNull();
  });
});
