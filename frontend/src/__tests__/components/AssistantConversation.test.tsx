import { seedComposer } from "../../lib/composerSeed";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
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

const convoState = vi.hoisted(() => ({
  actions: [] as unknown[],
  confirmationStatus: undefined as string | undefined,
}));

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
        view_references: [
          viewReference,
          convoState.confirmationStatus
            ? {
                ...confirmationReference,
                params: {
                  ...confirmationReference.params,
                  status: convoState.confirmationStatus,
                },
              }
            : confirmationReference,
        ],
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
  rejectPendingAction,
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

function PaneIds() {
  const { panelSet } = useConversationSpine();
  return (
    <span data-testid="pane-ids">
      {panelSet.map((view) => view.component_id).join(",")}
    </span>
  );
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
            <PaneIds />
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
    convoState.confirmationStatus = undefined;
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

  it("offers Undo and Not these on a tagged-payments reply; Not these undoes and asks which rows", async () => {
    convoState.actions = [
      {
        id: "action-tag",
        capability_name: "finance.annotate_transactions",
        label: "Set Tag 'party' on payments",
        status: "applied",
        undoable: true,
      },
    ];
    vi.mocked(streamTurn).mockResolvedValue(undefined);
    renderConversation();

    expect(
      await screen.findByRole("button", {
        name: "Undo set tag 'party' on payments",
      }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Not these" }));

    await waitFor(() => expect(undoAction).toHaveBeenCalledWith("action-tag"));
    await waitFor(() => expect(streamTurn).toHaveBeenCalledTimes(1));
    expect(vi.mocked(streamTurn).mock.calls[0][0]).toMatch(/Not these/);
  });

  it("puts words seeded from a page into the Jarvis box", async () => {
    renderConversation();
    const box = screen.getByLabelText("Message Jarvis");

    act(() => seedComposer("5 payments · Sat 12 Dec evening "));

    await waitFor(() =>
      expect(box).toHaveValue("5 payments · Sat 12 Dec evening "),
    );
  });

  it("keeps View References out of the transcript", async () => {
    renderConversation();

    await screen.findByText("Here are your tasks.");
    expect(screen.queryByTestId("view-reference")).not.toBeInTheDocument();
  });

  it("carries a reference chip that reopens the view in the Pane", async () => {
    renderConversation("/goals");

    const chip = await screen.findByRole("button", { name: "Task list ›" });
    // The view itself never renders in the rail, and a confirmation has no chip.
    expect(
      screen.queryByRole("button", { name: /Confirm action/ }),
    ).not.toBeInTheDocument();

    fireEvent.click(chip);

    expect(screen.getByTestId("pane-ids")).toHaveTextContent(/^tasks\.list$/);
    expect(screen.getByTestId("location")).toHaveTextContent("/");
    expect(screen.queryByText("Ship ticket 24")).not.toBeInTheDocument();
  });

  it("asks a destructive confirmation in the transcript, where Approve runs it", async () => {
    renderConversation("/planner");

    const card = await screen.findByTestId("confirmation-card");
    expect(card).toHaveTextContent("Permanently delete a task");
    expect(screen.getByTestId("conversation-transcript")).toContainElement(
      card,
    );
    // Not a chip, and not a Pane panel.
    expect(screen.getByTestId("pane-ids")).not.toHaveTextContent(
      "assistant.confirmation",
    );

    fireEvent.click(screen.getByTestId("confirm-approve"));

    await waitFor(() =>
      expect(approvePendingAction).toHaveBeenCalledWith("pending-1"),
    );
  });

  it("rejects from the transcript", async () => {
    renderConversation("/money");

    await screen.findByTestId("confirmation-card");
    fireEvent.click(screen.getByTestId("confirm-reject"));

    await waitFor(() =>
      expect(rejectPendingAction).toHaveBeenCalledWith("pending-1"),
    );
  });

  it("shows a resolved or expired confirmation as one quiet line", async () => {
    convoState.confirmationStatus = "expired";
    renderConversation();

    const card = await screen.findByTestId("confirmation-card");
    expect(card).toHaveTextContent("Permanently delete a task · Expired.");
    expect(screen.queryByTestId("confirm-approve")).not.toBeInTheDocument();
    expect(screen.queryByTestId("confirm-reject")).not.toBeInTheDocument();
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

  describe("sending", () => {
    async function ready() {
      renderConversation("/");
      await screen.findByText("Here are your tasks.");
      return screen.getByLabelText("Message Jarvis") as HTMLTextAreaElement;
    }

    it("restores the typed message and shows the error when the stream fails, and does not stay streaming", async () => {
      vi.mocked(streamTurn).mockRejectedValueOnce(new Error("Network down"));
      const box = await ready();

      fireEvent.change(box, { target: { value: "plan my week" } });
      fireEvent.keyDown(box, { key: "Enter" });

      expect(await screen.findByText("Network down")).toBeInTheDocument();
      await waitFor(() => expect(box).toHaveValue("plan my week"));
      // Not stuck streaming: Clear is enabled again and the draft can resend.
      expect(screen.getByRole("button", { name: "Clear" })).toBeEnabled();
      expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
    });

    it("restores the draft when the server streams an error event", async () => {
      vi.mocked(streamTurn).mockImplementationOnce(
        async (_message, onEvent) => {
          onEvent({ type: "error", message: "Model unavailable" });
        },
      );
      const box = await ready();

      fireEvent.change(box, { target: { value: "hello" } });
      fireEvent.click(screen.getByRole("button", { name: "Send" }));

      expect(await screen.findByText("Model unavailable")).toBeInTheDocument();
      await waitFor(() => expect(box).toHaveValue("hello"));
    });

    it("clears the box after a successful send", async () => {
      vi.mocked(streamTurn).mockResolvedValueOnce(undefined);
      const box = await ready();

      fireEvent.change(box, { target: { value: "hello" } });
      fireEvent.keyDown(box, { key: "Enter" });

      await waitFor(() => expect(streamTurn).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(box).toHaveValue(""));
    });

    it("does not send on Enter while an IME composition is active, or on Shift+Enter", async () => {
      const box = await ready();
      fireEvent.change(box, { target: { value: "konnichiwa" } });

      fireEvent.keyDown(box, { key: "Enter", isComposing: true });
      fireEvent.keyDown(box, { key: "Enter", shiftKey: true });

      expect(streamTurn).not.toHaveBeenCalled();
      expect(box).toHaveValue("konnichiwa");

      // Plain Enter after the composition ended still sends.
      fireEvent.keyDown(box, { key: "Enter" });
      await waitFor(() => expect(streamTurn).toHaveBeenCalledTimes(1));
    });
  });
});
