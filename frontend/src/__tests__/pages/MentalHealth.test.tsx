import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

const { useHealthIssuesMock } = vi.hoisted(() => ({
  useHealthIssuesMock: vi.fn(),
}));

vi.mock("../../components/FocusCoachDashboard", () => ({
  FocusCoachDashboard: () => <p>Focus coach dashboard</p>,
}));
vi.mock("../../hooks/useHealthIssues", () => ({
  useHealthIssues: useHealthIssuesMock,
}));
vi.mock("../../api/health", () => ({
  createHealthOccurrence: vi.fn(),
  findExactHealthIssue: vi.fn().mockResolvedValue([]),
}));
vi.mock("../../api/comments", () => ({}));

import { MentalHealth } from "../../pages/MentalHealth";

function renderPage(initial = "/mental-health") {
  useHealthIssuesMock.mockReturnValue({
    issues: [],
    loading: false,
    refresh: vi.fn(),
  });
  return render(
    <MemoryRouter initialEntries={[initial]}>
      <MentalHealth />
    </MemoryRouter>,
  );
}

describe("MentalHealth page", () => {
  it("defaults to the Focus tab", () => {
    renderPage();

    expect(screen.getByRole("button", { name: "Focus" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "Issues" })).toBeVisible();
    expect(screen.getByText("Focus coach dashboard")).toBeVisible();
  });

  it("renders mental issues without physical-only controls", () => {
    renderPage("/mental-health?tab=issues");

    expect(screen.getByLabelText("How are you feeling?")).toBeVisible();
    expect(screen.getByRole("button", { name: "Save feeling" })).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Anxiety and stress" }),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: "Physical" })).not.toBeInTheDocument();
    expect(screen.queryByText(/period/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/combined history/i)).not.toBeInTheDocument();
  });
});
