import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";

vi.mock("../../api/sleep", () => ({
  getSleepLogs: vi.fn(async () => [
    {
      id: "s1",
      date: "2026-09-11",
      bed_time: "23:00:00",
      wake_time: "07:00:00",
      quality_score: 4,
      nap_minutes: null,
      notes: null,
      status: "confirmed",
    },
  ]),
}));

import { getSleepLogs } from "../../api/sleep";
import { Sleep } from "../../pages/Sleep";

function renderPage(
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  return {
    invokeAction,
    ...render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/sleep"]}>
          <ViewActionsProvider value={actions}>
            <Routes>
              <Route path="/sleep" element={<Sleep />} />
            </Routes>
          </ViewActionsProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}

describe("Sleep workspace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders its registered Sleep View Component from the workspace route", async () => {
    renderPage();

    expect(
      screen.getByRole("heading", { name: "Sleep", level: 1 }),
    ).toBeVisible();
    expect(await screen.findByText("quality 4/5")).toBeInTheDocument();
    expect(screen.getByTestId("sleep-view")).toHaveTextContent("23:00");
  });

  it("logs sleep inline and refetches the workspace payload", async () => {
    const { invokeAction } = renderPage();

    await screen.findByTestId("sleep-view");
    fireEvent.click(screen.getByTestId("sleep-log-toggle"));
    fireEvent.change(screen.getByTestId("sleep-log-quality"), {
      target: { value: "5" },
    });
    fireEvent.click(screen.getByTestId("sleep-log-save"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("sleep.summary", "log", {
        quality_score: 5,
      }),
    );
    await waitFor(() => expect(getSleepLogs).toHaveBeenCalledTimes(2));
  });
});
