import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
import { taskStatusLabel } from "../../lib/taskStatus";
import "../../viewComponents";

function renderList(
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  render(
    <ViewActionsProvider value={actions}>
      <ViewComponentHost
        componentId="tasks.list"
        payload={{
          tasks: [{ id: "1", title: "Ship ticket 24", status: "confirmed" }],
        }}
      />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("TaskListView pane actions", () => {
  it("declares its capability allowlist in the registry", () => {
    const def = getViewComponent("tasks.list");

    expect(def?.actions?.complete.capability).toBe("tasks.complete");
    expect(def?.actions?.delete.capability).toBe("tasks.delete");
  });

  it("invokes the allowlisted complete capability with the task id", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("task-action-complete-1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "complete", {
        task_id: "1",
      }),
    );
  });

  it("invokes the allowlisted destructive action with the task id", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("task-action-delete-1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "delete", {
        task_id: "1",
      }),
    );
  });

  it("asks the user to confirm a staged destructive action in the panel", async () => {
    renderList(
      vi.fn(async () => ({ status: "pending", pending_action_id: "p1" })),
    );

    fireEvent.click(screen.getByTestId("task-action-delete-1"));

    expect(
      await screen.findByText("Confirm in the conversation."),
    ).toBeInTheDocument();
  });

  it("shows Done after a completed write", async () => {
    renderList();

    fireEvent.click(screen.getByTestId("task-action-complete-1"));

    expect(await screen.findByText("Done")).toBeInTheDocument();
  });

  it("labels a task status through the shared taskStatus module", () => {
    render(
      <ViewComponentHost
        componentId="tasks.list"
        payload={{
          tasks: [{ id: "2", title: "Working", status: "in_progress" }],
        }}
      />,
    );

    expect(
      screen.getByText(taskStatusLabel("in_progress")),
    ).toBeInTheDocument();
  });
});
