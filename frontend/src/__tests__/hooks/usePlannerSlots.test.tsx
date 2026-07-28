import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, act, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { usePlannerSlots } from "../../hooks/usePlannerSlots";

const mocks = vi.hoisted(() => ({
  createSlot: vi.fn(async () => ({
    id: "slot-1",
    title: "Morning focus",
    starts_at: "2026-05-28T09:00:00",
    ends_at: "2026-05-28T09:45:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    life_area: "work",
    effort_category: "deep_work",
    notes: null,
    tasks: [],
  })),
}));

vi.mock("../../api/planner", () => ({
  createSlot: mocks.createSlot,
  updateSlot: vi.fn(),
  deleteSlot: vi.fn(),
  fetchDayPlan: vi.fn(),
  generateAiPlan: vi.fn(),
  submitAiPlanFeedback: vi.fn(),
}));

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

function wrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

describe("usePlannerSlots", () => {
  it("stores life_area on the optimistic slot", async () => {
    queryClient.clear();
    queryClient.setQueryData(["dayPlan", "2026-05-28"], {
      date: "2026-05-28",
      scheduled_blocks: [],
      gcal_events: [],
      unscheduled_tasks: [],
      guidelines: [],
      digital_wellbeing: {
        segments: [],
        focus_block_compliance: [],
        focus_summary: {
          required_focus_minutes: null,
          today_focus_minutes: 0,
          in_block_distraction_minutes: 0,
          blocks: [],
        },
      },
    });

    const { result } = renderHook(() => usePlannerSlots("2026-05-28"), {
      wrapper,
    });

    act(() => {
      result.current.createSlot({
        block_type: "focus",
        source: "manual",
        starts_at: "2026-05-28T09:00:00",
        ends_at: "2026-05-28T09:45:00",
        life_area: "work",
      });
    });

    await waitFor(() => {
      const dayPlan = queryClient.getQueryData<{
        scheduled_blocks: Array<{ life_area?: string }>;
      }>(["dayPlan", "2026-05-28"]);
      expect(dayPlan?.scheduled_blocks[0]?.life_area).toBe("work");
    });
  });
});
