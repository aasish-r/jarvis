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
  it("keeps the Focus dashboard without a Mood section", () => {
    renderPage();

    expect(screen.getByRole("heading", { name: "Mental" })).toBeVisible();
    expect(screen.getByText("Focus today")).toBeVisible();
    expect(screen.queryByLabelText("Mood")).not.toBeInTheDocument();
  });

  it("keeps the Focus dashboard for the legacy issues query", () => {
    renderPage("/mental-health?tab=issues");

    expect(screen.getByText("Focus today")).toBeVisible();
    expect(
      screen.queryByLabelText("How are you feeling?"),
    ).not.toBeInTheDocument();
  });
});
