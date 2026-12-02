import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const viewReference = {
  component_id: "tasks.list",
  title: "Task list",
  params: {
    tasks: [{ id: "1", title: "Ship ticket 24", status: "confirmed" }],
  },
};

const confirmationReference = {
  component_id: "assistant.confirmation",
  title: "Confirm action",
  params: {
    pending_action_id: "pending-1",
    capability: "tasks.delete",
    summary: "Permanently delete a task",
  },
};

const undoableAction = {
  id: "action-1",
  capability_name: "tasks.create",
  label: "Tasks create",
  status: "applied",
  undoable: true,
};

const memoryAction = (
  over: Record<string, unknown> = {},
  label = "Saved under Planning",
) => ({
  id: "action-mem",
  capability_name: "memory.remember",
  label,
  status: "applied",
  undoable: true,
  memory: {
    memory_id: "mem-1",
    saved_under: "Planning",
    private: false,
    active: true,
    ...over,
  },
});

const convoState = vi.hoisted(() => ({ actions: [] as unknown[] }));

vi.mock("../../api/memories", () => ({
  listMemories: vi.fn(async () => ({
    memories: [
      {
        id: "mem-1",
        text: "Maid comes Tuesdays",
        category: "schedule",
        domain: "planning",
        kind: "fact",
        schedule: null,
        source: "conversation",
        source_quote: null,
        status: "active",
        created_at: "2026-09-11T10:00:00Z",
        updated_at: "2026-09-11T10:00:00Z",
        next_occurrence: null,
      },
    ],
    total: 1,
    enabled: true,
  })),
}));

vi.mock("../../api/healthPage", () => ({
  getHealthPage: vi.fn(async () => ({
    prompts: [
      { text: "Log today's weight", kind: "prompt", tip_key: null },
      { text: "How did you sleep?", kind: "prompt", tip_key: null },
    ],
  })),
  placeHealthCard: vi.fn(),
}));

vi.mock("../../api/conversation", () => ({
  getConversation: vi.fn(async () => ({
    id: "c1",
    status: "active",
    messages: [
      {
        id: "m1",
        role: "assistant",
        content: "Here are your tasks.",
        created_at: "2026-09-11T10:00:00Z",
        view_references: [viewReference, confirmationReference],
        actions: convoState.actions.length
          ? convoState.actions
          : [undoableAction],
      },
    ],
  })),
  clearConversation: vi.fn(async () => ({
    id: "c2",
    status: "active",
    messages: [],
  })),
  streamTurn: vi.fn(),
  approvePendingAction: vi.fn(async () => ({ status: "approved" })),
  rejectPendingAction: vi.fn(async () => ({ status: "rejected" })),
  undoAction: vi.fn(async () => ({ status: "undone" })),
  invokeAction: vi.fn(async () => ({ status: "executed" })),
}));

import {
  approvePendingAction,
  clearConversation,
  streamTurn,
  undoAction,
} from "../../api/conversation";
import "../../viewComponents";
import { PanelSet } from "../../components/PanelSet";
import { useConversationSpine } from "../../components/useConversationSpine";
import { AssistantConversation } from "../../components/AssistantConversation";
import { ConversationSpineProvider } from "../../components/ConversationSpine";
import { listMemories } from "../../api/memories";
import { ToastProvider } from "../../ui";

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location">{location.pathname}</span>;
}

function PaneProbe() {
  const { panelSet } = useConversationSpine();
  // Only the memory door's Pane: other views belong to the transcript tests' absence checks.
  const views = panelSet.filter((view) => view.component_id === "memory.list");
  return <PanelSet views={views} />;
}

function renderConversation(entry = "/") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[entry]}>
          <ConversationSpineProvider>
            <AssistantConversation />
            <PaneProbe />
            <LocationProbe />
          </ConversationSpineProvider>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("AssistantConversation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    convoState.actions = [];
  });

  it("guides the composer on Health: placeholder, prompts that fill without sending", async () => {
    renderConversation("/health");

    expect(
      screen.getByPlaceholderText(
        "Tell Jarvis what you ate, how you slept, or drop in a report…",
      ),
    ).toBeInTheDocument();
    fireEvent.click(await screen.findByText("How did you sleep?"));
    expect(screen.getByLabelText("Message Jarvis")).toHaveValue(
      "How did you sleep?",
    );
    expect(streamTurn).not.toHaveBeenCalled();
    expect(screen.queryByText("Log today's weight")).toBeInTheDocument();
  });

  it("leaves the composer unchanged elsewhere", () => {
    renderConversation("/");
    expect(screen.getByPlaceholderText("Message Jarvis…")).toBeInTheDocument();
    expect(screen.queryByText("Log today's weight")).not.toBeInTheDocument();
  });

  it("opens a saved memory in the Pane from its marker", async () => {
    convoState.actions = [memoryAction()];
    renderConversation();

    fireEvent.click(
      await screen.findByRole("button", { name: "Saved under Planning" }),
    );

    const row = await screen.findByTestId("memory-row-mem-1");
    expect(row).toHaveAttribute("aria-current", "true");
    expect(row).toHaveTextContent("Maid comes Tuesdays");
    expect(screen.getByRole("button", { name: "Undo" })).toBeInTheDocument();
    expect(screen.getByText("Here are your tasks.")).toBeInTheDocument();
  });

  it("says so when the memories can't be read, and leaves the Pane alone", async () => {
    convoState.actions = [memoryAction()];
    vi.mocked(listMemories).mockRejectedValueOnce(new Error("offline"));
    renderConversation();

    fireEvent.click(
      await screen.findByRole("button", { name: "Saved under Planning" }),
    );

    expect(
      await screen.findByText(
        "Couldn't open what Jarvis knows. Please try again.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("memory-row-mem-1")).not.toBeInTheDocument();
  });

  it("shows a private marker as plain text, not a button", async () => {
    convoState.actions = [
      memoryAction(
        { memory_id: null, saved_under: null, private: true },
        "Saved privately",
      ),
    ];
    renderConversation();

    expect(await screen.findByText("Saved privately")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Saved privately" }),
    ).not.toBeInTheDocument();
  });

  it("keeps View References out of the transcript", async () => {
    renderConversation();

    await screen.findByText("Here are your tasks.");
    expect(screen.queryByTestId("view-reference")).not.toBeInTheDocument();
  });

  it("keeps destructive confirmations out of the transcript", async () => {
    renderConversation();

    await screen.findByText("Here are your tasks.");
    expect(screen.queryByTestId("confirmation-card")).not.toBeInTheDocument();
    expect(approvePendingAction).not.toHaveBeenCalled();
  });

  it("offers an undo affordance for a reversible write", async () => {
    renderConversation();

    const undo = await screen.findByTestId("undo-action");
    fireEvent.click(undo);

    await waitFor(() => expect(undoAction).toHaveBeenCalledWith("action-1"));
  });

  it("returns to the root so an open Workspace closes with the Conversation", async () => {
    renderConversation("/tasks");

    await screen.findByText("Here are your tasks.");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));

    await waitFor(() => expect(clearConversation).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(/^\/$/),
    );
  });

  it("stays on the root route when the Side Panel is already idle", async () => {
    renderConversation("/");

    await screen.findByText("Here are your tasks.");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));

    await waitFor(() => expect(clearConversation).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId("location")).toHaveTextContent(/^\/$/);
  });
});
