import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/planner", () => ({
  createSlot: vi.fn(async () => ({ id: "slot-1" })),
  submitAiPlanFeedback: vi.fn(async () => {}),
  generateAiPlan: vi.fn(),
}));

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({
    user: { id: "u1" },
    loading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  }),
}));

import { createSlot, submitAiPlanFeedback } from "../../api/planner";
import { proposalStore } from "../../stores/proposalStore";
import {
  DayPlanView,
  type DayPlanViewPayload,
} from "../../viewComponents/DayPlanView";

const payload: DayPlanViewPayload = {
  date: "2026-05-28",
  proposal: {
    blocks: [
      {
        starts_at: "09:00",
        ends_at: "10:00",
        block_type: "focus",
        effort_category: "deep_work",
        life_area: "work",
        task_ids: ["t1"],
        reasoning: "Deep work goes in the morning.",
        is_existing_move: false,
      },
      {
        starts_at: "10:30",
        ends_at: "11:00",
        block_type: "break",
        effort_category: null,
        life_area: "personal",
        task_ids: [],
        reasoning: "Rest between blocks.",
        is_existing_move: false,
      },
    ],
    skipped_tasks: [],
    plan_summary: "Deep work first.",
  },
  task_titles: { t1: "Write the spec" },
};

function renderView(overrides: Partial<DayPlanViewPayload> = {}) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <DayPlanView payload={{ ...payload, ...overrides }} />
    </QueryClientProvider>,
  );
}

describe("DayPlanView", () => {
  beforeEach(() => {
    proposalStore.clear();
    vi.clearAllMocks();
  });

  it("renders the proposed blocks with resolved task titles", () => {
    renderView();

    expect(screen.getByTestId("day-plan-view")).toHaveTextContent(
      "Deep work first.",
    );
    expect(screen.getAllByTestId("plan-block")).toHaveLength(2);
    expect(screen.getByText("Write the spec")).toBeInTheDocument();
    expect(screen.getAllByText("break").length).toBeGreaterThan(0);
  });

  it("commits an accepted block through the slot creation path", async () => {
    renderView();

    fireEvent.click(screen.getAllByTestId("plan-accept")[0]);

    await waitFor(() =>
      expect(createSlot).toHaveBeenCalledWith({
        block_type: "focus",
        source: "ai",
        starts_at: "2026-05-28T09:00:00",
        ends_at: "2026-05-28T10:00:00",
        life_area: "work",
        effort_category: "deep_work",
        task_ids: ["t1"],
      }),
    );
    expect(submitAiPlanFeedback).toHaveBeenCalledWith(
      expect.objectContaining({
        action: "accept",
        block_index: 0,
        date: "2026-05-28",
      }),
    );
    expect(await screen.findByText("Accepted")).toBeInTheDocument();
  });

  it("rejects a block without creating a slot", async () => {
    renderView();

    fireEvent.click(screen.getAllByTestId("plan-reject")[0]);

    expect(await screen.findByText("Rejected")).toBeInTheDocument();
    expect(createSlot).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(submitAiPlanFeedback).toHaveBeenCalledWith(
        expect.objectContaining({
          action: "reject",
          block_index: 0,
          date: "2026-05-28",
        }),
      ),
    );
  });
});
