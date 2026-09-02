import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../components/MentalFocusDashboard", () => ({
  MentalFocusDashboard: () => <p>Focus today</p>,
}));

import { MentalHealth } from "../../pages/MentalHealth";

function renderPage(initial = "/mental-health") {
  return render(
    <MemoryRouter initialEntries={[initial]}>
      <MentalHealth />
    </MemoryRouter>,
  );
}

describe("MentalHealth page", () => {
  it("defaults to the Focus dashboard", () => {
    renderPage();

    expect(screen.getByRole("heading", { name: "Mental" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Issues" })).not.toBeInTheDocument();
    expect(screen.getByText("Focus today")).toBeVisible();
  });

  it("keeps the Focus dashboard for the legacy issues query", () => {
    renderPage("/mental-health?tab=issues");

    expect(screen.getByText("Focus today")).toBeVisible();
    expect(screen.queryByLabelText("How are you feeling?")).not.toBeInTheDocument();
  });
});
