import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/mental", () => ({
  getMentalFocusOverview: vi.fn(async () => ({
    date: "2026-06-27",
    focus_summary: {
      required_focus_minutes: 240,
      today_focus_minutes: 200,
      in_block_distraction_minutes: 19,
      blocks: [
        {
          status: "distracted",
          distraction_minutes: 19,
        },
      ],
    },
    day_distractions: {
      minutes: 37,
      opens: 18,
      sources: [{ label: "x.com", opens: 18, active_minutes: 37 }],
      segments: [],
      by_hour: [],
    },
    rules: [
      {
        id: "g1",
        text: "Focus for 4 hours daily",
        status: "behind",
        detail: "40m remaining",
      },
    ],
    progress: {
      days: [],
      follow_through: { done: 3, dropped: 1, rate: 0.75 },
      top_ruptures: [],
      plan_vs_reality: { planned_min: 240, focused_min: 200, note: null },
      has_history: false,
    },
  })),
}));

import { MentalFocusDashboard } from "../../components/MentalFocusDashboard";

function wrap() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <MemoryRouter>
      <QueryClientProvider client={qc}>
        <MentalFocusDashboard date="2026-06-27" />
      </QueryClientProvider>
    </MemoryRouter>
  );
}

describe("MentalFocusDashboard", () => {
  it("renders focus evidence with no focus habits", async () => {
    render(wrap());

    expect(await screen.findByText("Focus today")).toBeInTheDocument();
    expect(screen.getAllByText("3h 20m").length).toBeGreaterThan(0);
    expect(screen.getByText(/19m distracted/i)).toBeInTheDocument();
    expect(screen.getByText("x.com")).toBeInTheDocument();
    expect(screen.queryByText("Coaching")).not.toBeInTheDocument();
    expect(screen.queryByText(/grounded coaching/i)).not.toBeInTheDocument();
    expect(screen.getByText("Progress")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /manage rules/i })).toHaveAttribute(
      "href",
      "/settings/memory",
    );
    expect(screen.queryByText(/focus habits/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("reads follow-through as done and dropped counts", async () => {
    render(wrap());

    expect(
      await screen.findByText(/Follow-through: 3 done · 1 dropped/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/undefined/)).not.toBeInTheDocument();
    expect(screen.queryByText(/missed/)).not.toBeInTheDocument();
  });
});
