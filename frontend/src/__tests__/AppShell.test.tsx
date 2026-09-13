import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";

const mockedConversation = vi.hoisted(() => ({
  activeView: null as {
    component_id: string;
    title: string;
    params: Record<string, unknown>;
  } | null,
}));

vi.mock("../hooks/useConversation", () => ({
  useConversation: () => ({
    conversation: { id: "conversation", status: "active", messages: [] },
    loading: false,
    pendingUser: null,
    streamingText: "",
    thinking: false,
    error: null,
    isStreaming: false,
    activeView: mockedConversation.activeView,
    send: vi.fn(),
    clear: vi.fn(),
    closeView: vi.fn(),
    approvePending: vi.fn(),
    rejectPending: vi.fn(),
    undoAction: vi.fn(),
    invokeAction: vi.fn(),
  }),
}));

vi.mock("../stores/tasksPageStore", () => ({
  useTasksPageStore: () => ({ onDragEnd: undefined }),
}));

vi.mock("../stores/plannerPageStore", () => ({
  usePlannerPageStore: () => ({ onDragEnd: undefined }),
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

describe("AppShell", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedConversation.activeView = null;
  });

  it("keeps the Conversation present alongside a workspace route", () => {
    render(
        <MemoryRouter initialEntries={["/learnings"]}>
          <Routes>
            <Route
              path="/"
              element={<AppShell userName="Test User" onLogout={vi.fn()} />}
            >
              <Route path="learnings" element={<div>Learnings page</div>} />
            </Route>
          </Routes>
        </MemoryRouter>,
    );

    expect(screen.getByText("Learnings page")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Expand Jarvis conversation" }),
    ).toBeInTheDocument();
  });

  it("keeps the Conversation present on nested planner routes", () => {
    render(
        <MemoryRouter initialEntries={["/planner/sessions/block-1"]}>
          <Routes>
            <Route
              path="/"
              element={<AppShell userName="Test User" onLogout={vi.fn()} />}
            >
              <Route
                path="planner/sessions/:blockId"
                element={<div>Resolution page</div>}
              />
            </Route>
          </Routes>
        </MemoryRouter>,
    );

    expect(screen.getByText("Resolution page")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Jarvis" }));
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
  });

  it("renders a destructive confirmation in the persistent Side Panel", () => {
    mockedConversation.activeView = {
      component_id: "assistant.confirmation",
      title: "Confirm action",
      params: { pending_action_id: "pending", summary: "Delete this task" },
    };
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route
            path="/"
            element={<AppShell userName="Test User" onLogout={vi.fn()} />}
          >
            <Route index element={<div />} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByTestId("view-panel")).toContainElement(
      screen.getByTestId("confirmation-card"),
    );
    expect(screen.queryByTestId("view-reference")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close" })).not.toBeInTheDocument();
  });
});
