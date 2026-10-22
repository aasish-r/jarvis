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
        actions: [undoableAction],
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
  undoAction,
} from "../../api/conversation";
import "../../viewComponents";
import { AssistantConversation } from "../../components/AssistantConversation";
import { ConversationSpineProvider } from "../../components/ConversationSpine";

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location">{location.pathname}</span>;
}

function renderConversation(entry = "/") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <ConversationSpineProvider>
          <AssistantConversation />
          <LocationProbe />
        </ConversationSpineProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AssistantConversation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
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
