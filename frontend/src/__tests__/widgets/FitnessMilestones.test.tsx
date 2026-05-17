import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getMilestones: vi.fn(async () => ({
    milestones: [
      {
        id: "m1",
        kind: "event",
        date: "2026-05-10",
        title: "Fit into old jeans",
        detail: null,
        source: null,
      },
      {
        id: "m2",
        kind: "workout",
        date: "2026-05-04",
        title: "First pull-up",
        detail: null,
        source: null,
      },
      {
        id: "m3",
        kind: "event",
        date: "2026-04-12",
        title: "Crossed under 75kg",
        detail: null,
        source: null,
      },
      {
        id: "m4",
        kind: "workout",
        date: "2026-03-30",
        title: "5km run",
        detail: null,
        source: null,
      },
    ],
  })),
}));

import { FitnessMilestones } from "../../widgets/FitnessMilestones";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("FitnessMilestones widget", () => {
  it("shows only the last 3", async () => {
    render(wrap(<FitnessMilestones />));
    expect(await screen.findByText(/Fit into old jeans/)).toBeInTheDocument();
    expect(screen.getByText(/First pull-up/)).toBeInTheDocument();
    expect(screen.getByText(/Crossed under 75kg/)).toBeInTheDocument();
    expect(screen.queryByText(/5km run/)).not.toBeInTheDocument();
  });
});
