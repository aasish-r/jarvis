import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { useOpenTasks } from "../../hooks/useOpenTasks";

vi.mock("../../api/tasks", () => ({
  listOpenTasks: vi.fn(async () => ({
    data: [
      {
        id: "task-1",
        user_id: "u",
        title: "Refactor planner",
        description: null,
        priority: 2,
        status: "open",
        due_date: null,
        goal_id: null,
        life_area: "work",
        source_id: null,
        ai_reasoning: null,
        estimated_minutes: 45,
        effort_level: null,
        effort_category: "deep_work",
        scheduled_date: null,
        scheduled_time: null,
        completed_at: null,
        deferred_count: 0,
        comment_count: 0,
        created_at: "",
        updated_at: "",
      },
    ],
    total: null,
  })),
}));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useOpenTasks", () => {
  it("returns open tasks shaped as PlannerTaskSummary", async () => {
    const { result } = renderHook(() => useOpenTasks(), { wrapper });

    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.tasks).toEqual([
      {
        id: "task-1",
        title: "Refactor planner",
        priority: 2,
        effort_category: "deep_work",
        goal_id: null,
        life_area: "work",
        due_date: null,
        estimated_minutes: 45,
        completed_at: null,
      },
    ]);
  });
});
