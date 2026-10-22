import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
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
        componentId="goals.list"
        payload={{
          goals: [
            {
              id: "g1",
              name: "Run a marathon",
              why: "Stay healthy",
              status: "active",
              life_area: "personal",
              current_value: 5,
              target_value: 42.2,
              target_unit: "km",
              deadline: "2026-10-01",
            },
          ],
        }}
      />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("goals.list View Component", () => {
  it("renders goals from a typed payload", () => {
    render(
      <ViewComponentHost
        componentId="goals.list"
        payload={{
          goals: [
            {
              id: "g1",
              name: "Run a marathon",
              why: "Stay healthy",
              status: "active",
              life_area: "personal",
              current_value: 5,
              target_value: 42.2,
              target_unit: "km",
              deadline: "2026-10-01",
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("goals-list-view")).toHaveTextContent(
      "Run a marathon",
    );
    expect(screen.getByText("5 / 42.2 km")).toBeInTheDocument();
    expect(screen.getByText("active")).toBeInTheDocument();
  });

  it("renders an empty state", () => {
    render(
      <ViewComponentHost componentId="goals.list" payload={{ goals: [] }} />,
    );
    expect(screen.getByText(/No goals to show/i)).toBeInTheDocument();
  });

  it("declares its capability allowlist in the registry", () => {
    const def = getViewComponent("goals.list");

    expect(def?.actions?.status.capability).toBe("goals.update");
    expect(def?.actions?.delete.capability).toBe("goals.delete");
  });

  it("invokes the allowlisted status capability with the toggled status", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("goals.list", "status", {
        goal_id: "g1",
        status: "inactive",
      }),
    );
  });

  it("invokes the allowlisted destructive delete with the goal id", async () => {
    const invokeAction = renderList(
      vi.fn(async () => ({ status: "pending", pending_action_id: "p1" })),
    );

    fireEvent.click(screen.getByTestId("goal-action-delete-g1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("goals.list", "delete", {
        goal_id: "g1",
      }),
    );
    expect(
      await screen.findByText("Confirm in the panel."),
    ).toBeInTheDocument();
  });

  it("reflects a completed status change", async () => {
    renderList();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    expect(await screen.findByText("Activate")).toBeInTheDocument();
  });
});
