import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
import "../../viewComponents";

function renderView(
  componentId: string,
  payload: Record<string, unknown>,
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
      <ViewComponentHost componentId={componentId} payload={payload} />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("Sleep and Mood inline logging", () => {
  it("declares the logging capability allowlist for sleep", () => {
    const def = getViewComponent("sleep.summary");

    expect(def?.actions?.log.capability).toBe("sleep.log");
    expect(def?.actions?.log.label).toBe("Log sleep");
  });

  it("declares the logging capability allowlist for mood", () => {
    const def = getViewComponent("mental.mood");

    expect(def?.actions?.log.capability).toBe("mental.log_session");
    expect(def?.actions?.log.label).toBe("Log session");
  });

  it("invokes sleep.log with the parsed inline draft", async () => {
    const invokeAction = renderView("sleep.summary", { logs: [] });

    fireEvent.click(screen.getByTestId("sleep-log-toggle"));
    fireEvent.change(screen.getByTestId("sleep-log-bed"), {
      target: { value: "23:00" },
    });
    fireEvent.change(screen.getByTestId("sleep-log-quality"), {
      target: { value: "4" },
    });
    fireEvent.click(screen.getByTestId("sleep-log-save"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("sleep.summary", "log", {
        bed_time: "23:00",
        quality_score: 4,
      }),
    );
  });

  it("shows Done after a logged sleep write", async () => {
    renderView("sleep.summary", { logs: [] });

    fireEvent.click(screen.getByTestId("sleep-log-toggle"));
    fireEvent.change(screen.getByTestId("sleep-log-quality"), {
      target: { value: "3" },
    });
    fireEvent.click(screen.getByTestId("sleep-log-save"));

    expect(await screen.findByText("Logged")).toBeInTheDocument();
  });

  it("invokes mental.log_session with the session type and scores", async () => {
    const invokeAction = renderView("mental.mood", { logs: [] });

    fireEvent.click(screen.getByTestId("mood-log-toggle"));
    fireEvent.change(screen.getByTestId("mood-log-session-type"), {
      target: { value: "meditation" },
    });
    fireEvent.change(screen.getByTestId("mood-log-mood"), {
      target: { value: "7" },
    });
    fireEvent.click(screen.getByTestId("mood-log-save"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("mental.mood", "log", {
        session_type: "meditation",
        mood_score: 7,
      }),
    );
  });

  it("hides the inline form when the action is not allowlisted", () => {
    render(<ViewComponentHost componentId="sleep.summary" payload={{ logs: [] }} />);

    expect(screen.queryByTestId("sleep-log-toggle")).not.toBeInTheDocument();
  });
});
