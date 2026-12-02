import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../hooks/useGCalConnection", () => ({
  useGCalConnection: () => ({ data: { status: "inactive" } }),
}));

import { PlannerSetupCard } from "../../components/PlannerSetupCard";

function LocationProbe() {
  const location = useLocation();
  return <p data-testid="location">{location.pathname}</p>;
}

function renderCard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/planner"]}>
        <Routes>
          <Route
            path="/planner"
            element={
              <PlannerSetupCard
                hasScheduledBlocks={false}
                onDismiss={vi.fn()}
              />
            }
          />
          <Route path="/settings/:section" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("PlannerSetupCard", () => {
  it("sends Connect Google Calendar to Settings › Connections", () => {
    renderCard();

    fireEvent.click(
      screen.getByRole("button", { name: /connect google calendar/i }),
    );

    expect(screen.getByTestId("location")).toHaveTextContent(
      /^\/settings\/connections$/,
    );
  });
});
