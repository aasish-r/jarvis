import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ViewPanel } from "../components/ViewPanel";
import { queryKeys } from "../lib/queryKeys";
import type { UserSettings } from "../types/settings";
import { ConfirmProvider, ToastProvider } from "../ui";

const api = vi.hoisted(() => ({
  getSettings: vi.fn(),
  updateSettings: vi.fn(),
}));
vi.mock("../api/settings", () => api);
vi.mock("../viewComponents", () => ({
  ViewComponentHost: () => <div data-testid="host" />,
}));

function settings(home: UserSettings["surfaces"]["home"]): UserSettings {
  return {
    id: "s",
    push_level: 3,
    show_planner_setup: false,
    coach_sources: {
      journal: true,
      calendar_timetable: true,
      activity_health: false,
      cycle: false,
    },
    coach_methods: {
      anchor_if_then: true,
      smallest_step: true,
      obstacle_contrast: true,
      coping_plan: true,
      fresh_start: true,
    },
    memory_enabled: true,
    surfaces: { home, health: [] },
  };
}

const weight = {
  component_id: "fitness.weight_trend",
  title: "Weight trend",
  params: {},
};

function renderPanel(
  view: typeof weight,
  home: UserSettings["surfaces"]["home"],
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  client.setQueryData(queryKeys.settings(), settings(home));
  api.getSettings.mockResolvedValue(settings(home));
  return render(
    <QueryClientProvider client={client}>
      <ConfirmProvider>
        <ToastProvider>
          <ViewPanel view={view} />
        </ToastProvider>
      </ConfirmProvider>
    </QueryClientProvider>,
  );
}

describe("Add to Home on a Pane header", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.updateSettings.mockImplementation(
      async (update: {
        surfaces: { home: UserSettings["surfaces"]["home"] };
      }) => settings(update.surfaces.home),
    );
  });
  afterEach(cleanup);

  it("gives an addable view one Add to Home button and any other view none", () => {
    renderPanel(weight, []);
    expect(screen.getAllByRole("button", { name: "Add to Home" })).toHaveLength(
      1,
    );
    cleanup();

    renderPanel(
      { component_id: "tasks.list", title: "Task list", params: {} },
      [],
    );
    expect(screen.queryByRole("button", { name: "Add to Home" })).toBeNull();
  });

  it("adds to Health instead when the Pane was opened from Health (#576 AC9)", () => {
    window.history.replaceState({ usr: { paneFrom: "/health" } }, "", "/");
    try {
      renderPanel(weight, []);
      expect(
        screen.getByRole("button", { name: "Add to Health" }),
      ).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Add to Home" })).toBeNull();
    } finally {
      window.history.replaceState(null, "", "/");
    }
  });

  it("puts the view on the next screen with room, toasts, and Undo removes it", async () => {
    renderPanel(weight, []);

    fireEvent.click(screen.getByRole("button", { name: "Add to Home" }));

    await waitFor(() =>
      expect(api.updateSettings).toHaveBeenCalledWith({
        surfaces: {
          home: [[{ view_id: "fitness.weight_trend", props: {} }]],
        },
      }),
    );
    expect(
      await screen.findByText("Added Weight trend to Home · screen 2"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(api.updateSettings).toHaveBeenLastCalledWith({
        surfaces: { home: [] },
      }),
    );
  });

  it("opens a new screen when the existing ones are full", async () => {
    renderPanel(weight, [
      [
        { view_id: "planner.dayCalendar", props: {} },
        { view_id: "tasks.whiteboard", props: {} },
      ],
    ]);

    fireEvent.click(screen.getByRole("button", { name: "Add to Home" }));

    expect(
      await screen.findByText("Added Weight trend to Home · screen 3"),
    ).toBeInTheDocument();
  });

  it("hides the button once the view is already on Home", () => {
    renderPanel(weight, [[{ view_id: "fitness.weight_trend", props: {} }]]);

    expect(screen.queryByRole("button", { name: "Add to Home" })).toBeNull();
  });
});
