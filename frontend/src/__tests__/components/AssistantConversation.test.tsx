import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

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
  clearConversation: vi.fn(),
  streamTurn: vi.fn(),
  approvePendingAction: vi.fn(async () => ({ status: "approved" })),
  rejectPendingAction: vi.fn(async () => ({ status: "rejected" })),
  undoAction: vi.fn(async () => ({ status: "undone" })),
}));

import {
  approvePendingAction,
  undoAction,
} from "../../api/conversation";
import "../../viewComponents";
import { AssistantConversation } from "../../components/AssistantConversation";

function renderConversation() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AssistantConversation />
    </QueryClientProvider>,
  );
}

describe("AssistantConversation View References", () => {
  it("leaves a View Reference in the transcript and opens it in the side panel", async () => {
    renderConversation();

    const reference = await screen.findByTestId("view-reference");
    expect(reference).toHaveTextContent("Task list");
    expect(screen.queryByTestId("view-panel")).not.toBeInTheDocument();

    fireEvent.click(reference);

    expect(screen.getByTestId("view-panel")).toBeInTheDocument();
    expect(screen.getByText("Ship ticket 24")).toBeInTheDocument();
  });

  it("renders a destructive confirmation inline and approves it", async () => {
    renderConversation();

    const card = await screen.findByTestId("confirmation-card");
    expect(card).toHaveTextContent("Permanently delete a task");

    fireEvent.click(screen.getByTestId("confirm-approve"));

    await waitFor(() =>
      expect(approvePendingAction).toHaveBeenCalledWith("pending-1"),
    );
  });

  it("offers an undo affordance for a reversible write", async () => {
    renderConversation();

    const undo = await screen.findByTestId("undo-action");
    fireEvent.click(undo);

    await waitFor(() => expect(undoAction).toHaveBeenCalledWith("action-1"));
  });
});
