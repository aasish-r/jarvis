import { act, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { GoalWorkspaceHeader } from "../../components/GoalWorkspaceHeader";
import type { WorkspaceGoal } from "../../components/GoalWorkspaceList";
import type { InvokeActionResult } from "../../types/conversation";
import { ToastProvider } from "../../ui";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";

function goal(status: string): WorkspaceGoal {
  return {
    id: "g1",
    name: "Run a 10k",
    description: null,
    why: "",
    category: null,
    target_value: null,
    current_value: null,
    unit: null,
    deadline: null,
    status,
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    life_area: "personal",
    parent_goal_id: null,
    commitments: [],
  };
}

function renderHeader(initial: WorkspaceGoal) {
  const invokeAction = vi.fn(
    async (): Promise<InvokeActionResult> =>
      ({ status: "executed" }) as InvokeActionResult,
  );
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const ui = (g: WorkspaceGoal) => (
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ViewActionsProvider value={actions}>
          <GoalWorkspaceHeader
            goal={g}
            onEdit={vi.fn()}
            onActionComplete={vi.fn()}
          />
        </ViewActionsProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
  const view = render(ui(initial));
  return { invokeAction, rerender: (g: WorkspaceGoal) => view.rerender(ui(g)) };
}

describe("GoalWorkspaceHeader", () => {
  it("follows the goal's refetched status after its own status write", async () => {
    const { invokeAction, rerender } = renderHeader(goal("active"));

    await act(async () => {
      fireEvent.click(screen.getByTestId("goal-action-status-g1"));
    });
    // Before the refetch lands, the header already shows the new status.
    expect(screen.getByTestId("goal-action-status-g1")).toHaveTextContent(
      "Activate",
    );

    // The refetch confirms it, then the Assistant reactivates the goal.
    rerender(goal("inactive"));
    expect(screen.getByTestId("goal-action-status-g1")).toHaveTextContent(
      "Activate",
    );
    rerender(goal("active"));
    expect(screen.getByTestId("goal-action-status-g1")).toHaveTextContent(
      "Deactivate",
    );
    expect(invokeAction).toHaveBeenCalledTimes(1);
  });
});
