import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { ToastContext, type ShowToast } from "../../ui/useToast";
import type { ViewComponentAction } from "../registry";
import { TaskSummaryList } from "../TaskSummaryList";
import { ViewActionsProvider, type ViewActions } from "../ViewActionsContext";

const COMPLETE: ViewComponentAction = {
  capability: "tasks.complete",
  label: "Complete",
};

const ACTIONS: Record<string, ViewComponentAction> = { complete: COMPLETE };

function makeActions(invokeAction: ViewActions["invokeAction"]): ViewActions {
  return {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
}

function wrapper(value: ViewActions, showToast: ShowToast) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <ViewActionsProvider value={value}>
        <ToastContext.Provider value={showToast}>
          {children}
        </ToastContext.Provider>
      </ViewActionsProvider>
    );
  };
}

function renderList(
  invokeAction: ViewActions["invokeAction"],
  showToast: ShowToast = () => {},
  onActionComplete?: () => void,
) {
  return render(
    <TaskSummaryList
      tasks={[{ id: "t1", title: "Ship it" }]}
      componentId="tasks.list"
      actions={ACTIONS}
      onActionComplete={onActionComplete}
    />,
    { wrapper: wrapper(makeActions(invokeAction), showToast) },
  );
}

describe("TaskSummaryList inline writes", () => {
  it("reports a rejected inline write instead of failing silently", async () => {
    const invokeAction = vi.fn(async () => {
      throw new Error("boom");
    });
    const showToast = vi.fn<ShowToast>();

    renderList(invokeAction, showToast);

    fireEvent.click(screen.getByTestId("task-action-complete-t1"));

    await waitFor(() => {
      expect(showToast).toHaveBeenCalledWith({
        message: "Couldn't update that task. Try again.",
        tone: "danger",
      });
    });
  });

  it("still records the settled action on the row after a successful write", async () => {
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    const showToast = vi.fn<ShowToast>();
    const onActionComplete = vi.fn();

    renderList(invokeAction, showToast, onActionComplete);

    fireEvent.click(screen.getByTestId("task-action-complete-t1"));

    await waitFor(() => expect(onActionComplete).toHaveBeenCalledTimes(1));
    expect(showToast).not.toHaveBeenCalled();
    expect(screen.getByTestId("task-action-complete-t1")).toHaveTextContent(
      "Done",
    );
  });
});
