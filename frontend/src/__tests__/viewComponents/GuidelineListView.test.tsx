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
        componentId="guidelines.list"
        payload={{
          guidelines: [
            {
              id: "gl1",
              text: "No deep work after 6pm",
              is_hard: false,
              dow_mask: "MTWTF--",
              status: "active",
            },
          ],
        }}
      />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("guidelines.list View Component", () => {
  it("renders guidelines from a typed payload", () => {
    render(
      <ViewComponentHost
        componentId="guidelines.list"
        payload={{
          guidelines: [
            {
              id: "gl1",
              text: "No deep work after 6pm",
              is_hard: true,
              dow_mask: "MTWTF--",
              status: "active",
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("guidelines-list-view")).toHaveTextContent(
      "No deep work after 6pm",
    );
    expect(screen.getByText("Applies weekdays")).toBeInTheDocument();
    expect(screen.getByText("hard")).toBeInTheDocument();
  });

  it("renders an empty state", () => {
    render(
      <ViewComponentHost
        componentId="guidelines.list"
        payload={{ guidelines: [] }}
      />,
    );
    expect(screen.getByText(/No guidelines to show/i)).toBeInTheDocument();
  });

  it("declares its capability allowlist in the registry", () => {
    const def = getViewComponent("guidelines.list");

    expect(def?.actions?.toggle.capability).toBe("guidelines.update");
    expect(def?.actions?.archive.capability).toBe("guidelines.archive");
  });

  it("invokes the allowlisted strictness toggle with the flipped value", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("guideline-action-toggle-gl1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("guidelines.list", "toggle", {
        guideline_id: "gl1",
        is_hard: true,
      }),
    );
  });

  it("invokes the allowlisted archive with the guideline id", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("guideline-action-archive-gl1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("guidelines.list", "archive", {
        guideline_id: "gl1",
      }),
    );
  });
});
