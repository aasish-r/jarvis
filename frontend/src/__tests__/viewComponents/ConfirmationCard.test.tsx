import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmationCard } from "../../viewComponents/ConfirmationCard";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";

function renderCard() {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction: vi.fn(async () => ({ status: "executed" })),
  };
  render(
    <ViewActionsProvider value={actions}>
      <ConfirmationCard
        payload={{
          pending_action_id: "p1",
          capability: "tasks.delete",
          summary: "Permanently delete a task",
        }}
      />
    </ViewActionsProvider>,
  );
  return actions;
}

describe("ConfirmationCard", () => {
  it("renders the pending action summary and structured buttons", () => {
    renderCard();

    expect(screen.getByTestId("confirmation-card")).toHaveTextContent(
      "Permanently delete a task",
    );
    expect(screen.getByTestId("confirm-approve")).toBeInTheDocument();
    expect(screen.getByTestId("confirm-reject")).toBeInTheDocument();
  });

  it("approves the pending action", async () => {
    const actions = renderCard();

    fireEvent.click(screen.getByTestId("confirm-approve"));

    await waitFor(() =>
      expect(actions.approvePending).toHaveBeenCalledWith("p1"),
    );
  });

  it("rejects the pending action", async () => {
    const actions = renderCard();

    fireEvent.click(screen.getByTestId("confirm-reject"));

    await waitFor(() =>
      expect(actions.rejectPending).toHaveBeenCalledWith("p1"),
    );
  });

  it.each([
    ["approved", "Approved."],
    ["rejected", "Rejected."],
    ["expired", "Expired."],
  ] as const)("a %s card shows its outcome and no buttons", (status, label) => {
    render(
      <ConfirmationCard
        payload={{ pending_action_id: "p1", summary: "Delete a task", status }}
      />,
    );

    expect(screen.getByTestId("confirmation-card")).toHaveTextContent(label);
    expect(screen.queryByTestId("confirm-approve")).toBeNull();
    expect(screen.queryByTestId("confirm-reject")).toBeNull();
  });
});
