import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../components/MentalFocusDashboard", () => ({
  MentalFocusDashboard: () => <p>Focus today</p>,
}));

vi.mock("../../api/mental", () => ({
  getMentalLogs: vi.fn(async () => [
    {
      id: "m1",
      date: "2026-09-11",
      session_type: "meditation",
      duration_minutes: 15,
      mood_score: 7,
      energy_level: 6,
      distraction_count: null,
      flow_state: null,
      emotional_notes: null,
      status: "confirmed",
    },
  ]),
}));

import { MentalHealth } from "../../pages/MentalHealth";

function renderPage(initial = "/mental-health") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initial]}>
        <MentalHealth />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("MentalHealth page", () => {
  it("composes the Mood View Component into the Mental workspace", async () => {
    renderPage();

    expect(screen.getByRole("heading", { name: "Mental" })).toBeVisible();
    expect(await screen.findByText("meditation")).toBeInTheDocument();
    expect(screen.getByTestId("mood-view")).toHaveTextContent("mood 7/10");
  });

  it("keeps the Focus dashboard for the legacy issues query", () => {
    renderPage("/mental-health?tab=issues");

    expect(screen.getByText("Focus today")).toBeVisible();
    expect(screen.queryByLabelText("How are you feeling?")).not.toBeInTheDocument();
  });
});
