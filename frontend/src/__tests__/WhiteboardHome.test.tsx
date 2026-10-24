import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";
import { PanelSet } from "../components/PanelSet";
import { ConfirmProvider, ToastProvider } from "../ui";
import type { BoardCard, WhiteboardRead } from "../types/whiteboard";

const conversation = vi.hoisted(() => ({
  panelSet: [] as {
    component_id: string;
    title: string;
    params: Record<string, unknown>;
  }[],
  messages: [] as {
    id: string;
    role: "user" | "assistant";
    content: string;
  }[],
}));

vi.mock("../hooks/useConversation", () => ({
  useConversation: () => ({
    conversation: {
      id: "conversation",
      status: "active",
      messages: conversation.messages,
    },
    loading: false,
    pendingUser: null,
    streamingText: "",
    thinking: false,
    error: null,
    isStreaming: false,
    liveConfirmations: [],
    panelSet: conversation.panelSet,
    idleViews: [
      { component_id: "tasks.whiteboard", title: "Whiteboard", params: {} },
    ],
    send: vi.fn(),
    clear: vi.fn(),
    startSessionResolution: vi.fn(),
    approvePending: vi.fn(),
    rejectPending: vi.fn(),
    undoAction: vi.fn(),
    invokeAction: vi.fn(),
  }),
}));

const whiteboard = vi.hoisted(() => ({
  board: null as WhiteboardRead | null,
}));

vi.mock("../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: whiteboard.board, loading: false }),
}));

vi.mock("../components/BellDropdown", () => ({
  BellDropdown: () => <div data-testid="bell" />,
}));

vi.mock("../components/TopNav", () => ({
  TopNav: ({ onToggleRail }: { onToggleRail: () => void }) => (
    <header data-testid="topnav">
      <button onClick={onToggleRail}>Jarvis</button>
    </header>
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

function readableBoard(): WhiteboardRead {
  const zones = {
    today: [
      card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
    ],
    this_week: [],
    someday: [],
    crossed_off: [],
  };
  return {
    date: "2026-10-23",
    order_mode: "coach",
    zones,
    counts: {
      today: zones.today.length,
      this_week: 0,
      someday: 0,
      crossed_off: 0,
    },
  };
}

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

function renderHome() {
  return render(
    <QueryClientProvider client={queryClient}>
      <ConfirmProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={["/"]}>
            <Routes>
              <Route
                path="/"
                element={<AppShell userName="Test User" onLogout={vi.fn()} />}
              >
                <Route index element={<div>Home</div>} />
              </Route>
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </ConfirmProvider>
    </QueryClientProvider>,
  );
}

describe("whiteboard home", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    conversation.panelSet = [];
    conversation.messages = [];
    whiteboard.board = readableBoard();
    mockViewport(false);
  });

  it("renders the whiteboard as the idle Side Panel on `/`", () => {
    renderHome();

    const panel = screen.getByTestId("view-panel");
    expect(panel).toHaveAttribute("data-component-id", "tasks.whiteboard");
    expect(panel).toHaveAttribute("data-fill", "true");
    expect(screen.getByTestId("whiteboard-canvas")).toBeInTheDocument();
    expect(screen.getByText("Write the spec")).toBeInTheDocument();
  });

  it("lets a turn replace the idle board with another view", () => {
    conversation.panelSet = [
      {
        component_id: "tasks.list",
        title: "Task list",
        params: { tasks: [{ id: "9", title: "Ship ticket" }] },
      },
    ];

    renderHome();

    expect(screen.queryByTestId("whiteboard-canvas")).not.toBeInTheDocument();
    expect(screen.getByText("Ship ticket")).toBeInTheDocument();
    expect(screen.getByTestId("view-panel")).toHaveAttribute(
      "data-component-id",
      "tasks.list",
    );
  });

  it("puts a fill view first in a mixed Panel Set", () => {
    render(
      <ConfirmProvider>
        <ToastProvider>
          <PanelSet
            views={[
              {
                component_id: "tasks.list",
                title: "Task list",
                params: { tasks: [{ id: "9", title: "Ship ticket" }] },
              },
              {
                component_id: "tasks.whiteboard",
                title: "Whiteboard",
                params: {},
              },
            ]}
          />
        </ToastProvider>
      </ConfirmProvider>,
    );

    const panels = screen.getAllByTestId("view-panel");
    expect(panels[0]).toHaveAttribute("data-component-id", "tasks.whiteboard");
    expect(panels[0]).toHaveAttribute("data-fill", "true");
    expect(panels[1]).toHaveAttribute("data-component-id", "tasks.list");
  });

  it("shows the mobile list and keeps the Conversation reachable at mobile width", () => {
    mockViewport(true);
    conversation.messages = [
      { id: "m1", role: "assistant", content: "Morning." },
    ];

    renderHome();

    expect(screen.getByTestId("whiteboard-mobile-list")).toBeInTheDocument();
    expect(screen.queryByTestId("whiteboard-canvas")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Message Jarvis")).not.toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: /jarvis · 1 message/i }),
    );

    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
    // Expanding the Conversation must not unmount the board or its data.
    expect(screen.getByTestId("whiteboard-mobile-list")).toBeInTheDocument();
    expect(screen.getByText("Write the spec")).toBeInTheDocument();
  });
});
