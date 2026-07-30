import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { useHealthTimelineMock } = vi.hoisted(() => ({
  useHealthTimelineMock: vi.fn(),
}));

vi.mock("../../hooks/useHealthTimeline", () => ({
  useHealthTimeline: useHealthTimelineMock,
}));

import { WholeHealth } from "../../pages/WholeHealth";

const timeline = [
  {
    occurrence_id: "physical-1",
    issue_id: "headache",
    issue_name: "Headache",
    domain: "physical" as const,
    start_date: "2026-07-24",
    end_date: null,
    severity: 2,
    context: null,
    issue_status: "open" as const,
  },
  {
    occurrence_id: "mental-1",
    issue_id: "anxiety",
    issue_name: "Anxiety",
    domain: "mental" as const,
    start_date: "2026-07-24",
    end_date: null,
    severity: null,
    context: null,
    issue_status: "open" as const,
  },
];

function renderPage() {
  return render(
    <MemoryRouter>
      <WholeHealth />
    </MemoryRouter>,
  );
}

describe("WholeHealth", () => {
  beforeEach(() => {
    useHealthTimelineMock.mockReturnValue({ items: timeline, loading: false });
  });

  it("shows recorded concerns by domain and links to a combined visit brief", () => {
    renderPage();

    expect(screen.getByText("Your recorded week")).toBeVisible();
    expect(screen.getByText("Headache")).toBeVisible();
    expect(screen.getByText("Anxiety")).toBeVisible();
    expect(screen.getByText("Physical")).toBeVisible();
    expect(screen.getByText("Mental")).toBeVisible();
    expect(screen.getByRole("link", { name: "Prepare a visit brief" })).toHaveAttribute(
      "href",
      "/health/visit-brief?domain=combined",
    );
  });

  it("describes same-day records without causal language", () => {
    renderPage();

    expect(screen.getByText(/recorded on the same day/i)).toBeVisible();
    expect(screen.queryByText(/caused|because|related to/i)).not.toBeInTheDocument();
  });

  it("invites domain-specific logging when no records are returned", () => {
    useHealthTimelineMock.mockReturnValue({ items: [], loading: false });
    renderPage();

    expect(screen.getByText(/no records in this range/i)).toBeVisible();
    expect(screen.getByRole("link", { name: "Fitness" })).toHaveAttribute("href", "/fitness?tab=issues");
    expect(screen.getByRole("link", { name: "Mental Health" })).toHaveAttribute("href", "/mental-health?tab=issues");
  });

  it("shows a load error instead of inviting new logging", () => {
    useHealthTimelineMock.mockReturnValue({ items: [], loading: false, isError: true });
    renderPage();

    expect(screen.getByText(/couldn't load your health timeline/i)).toBeVisible();
    expect(screen.queryByText(/no records in this range/i)).not.toBeInTheDocument();
  });
});
