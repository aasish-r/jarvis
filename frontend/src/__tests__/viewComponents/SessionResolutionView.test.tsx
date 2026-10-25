import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
import type { SessionResolutionPayload } from "../../viewComponents/SessionResolutionView";
import "../../viewComponents";

function payload(): SessionResolutionPayload {
  return {
    block: {
      id: "block-1",
      title: "Deep work",
      starts_at: "2026-07-03T09:00:00",
      ends_at: "2026-07-03T10:00:00",
      block_type: "focus",
      effort_category: "deep_work",
      life_area: "work",
      status: "planned",
      notes: null,
    },
    feedback: null,
  };
}

function renderView(
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
  viewPayload: SessionResolutionPayload = payload(),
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
        componentId="planner.sessionResolution"
        payload={viewPayload}
      />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("planner.sessionResolution View Component", () => {
  it("renders the session from its payload", () => {
    renderView();

    expect(screen.getByTestId("session-resolution-view")).toHaveTextContent(
      "Deep work",
    );
    expect(screen.getByText(/09:00 – 10:00/)).toBeInTheDocument();
  });

  it("lists the block's attached tasks above the check-in ratings", () => {
    renderView(undefined, {
      ...payload(),
      block: {
        ...payload().block,
        tasks: [
          { id: "t1", title: "Write intro" },
          { id: "t2", title: "Review the PR" },
        ],
      },
    });

    const list = screen.getByTestId("session-tasks");
    expect(list).toHaveTextContent("Write intro");
    expect(list).toHaveTextContent("Review the PR");

    const ratings = screen.getByText("Focus quality");
    expect(
      list.compareDocumentPosition(ratings) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("renders the unchanged check-in when the block has no tasks", () => {
    renderView();

    expect(screen.queryByTestId("session-tasks")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Focus quality 4" }),
    ).toBeInTheDocument();
  });

  it("declares its resolve action in the registry", () => {
    const def = getViewComponent("planner.sessionResolution");

    expect(def?.form).toBe("pane");
    expect(def?.actions?.resolve.capability).toBe("planner.resolve_session");
  });

  it("invokes the allowlisted resolve action for a done session", async () => {
    const invokeAction = renderView();

    fireEvent.click(screen.getByRole("button", { name: "Focus quality 4" }));
    fireEvent.click(screen.getByRole("button", { name: "Work done 3" }));
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.sessionResolution",
        "resolve",
        {
          block_id: "block-1",
          outcome: "done",
          focus_rating: 4,
          work_rating: 3,
          note: null,
        },
      ),
    );
  });

  it("shows a resolved session instead of the form", () => {
    renderView(undefined, {
      ...payload(),
      block: { ...payload().block, status: "done" },
      feedback: {
        id: "f1",
        time_block_id: "block-1",
        focus_rating: 4,
        work_rating: 3,
        note: "good session",
        learning_id: null,
      },
    });

    expect(screen.getByTestId("session-resolution-saved")).toHaveTextContent(
      "Marked done",
    );
    expect(
      screen.queryByRole("button", { name: /save/i }),
    ).not.toBeInTheDocument();
  });
});
