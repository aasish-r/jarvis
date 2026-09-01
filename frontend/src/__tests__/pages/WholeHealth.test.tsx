import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { useHealthTimelineMock } = vi.hoisted(() => ({
  useHealthTimelineMock: vi.fn(),
}));
const { useHealthProfileMock } = vi.hoisted(() => ({
  useHealthProfileMock: vi.fn(),
}));

vi.mock("../../hooks/useHealthTimeline", () => ({
  useHealthTimeline: useHealthTimelineMock,
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));

import { WholeHealth } from "../../pages/WholeHealth";

const timeline = [
  {
    occurrence_id: "physical-1",
    issue_id: "headache",
    issue_name: "Headache",
    domain: "physical" as const,
    start_date: "2026-07-20",
    end_date: "2026-07-22",
    severity: 2,
    context: null,
    issue_status: "open" as const,
    cycle_timing: "3 days after your recorded period ended",
  },
  {
    occurrence_id: "mental-1",
    issue_id: "anxiety",
    issue_name: "Anxiety",
    domain: "mental" as const,
    start_date: "2026-07-22",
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
    useHealthProfileMock.mockReturnValue({ profiles: [], role: "owner", canManageBriefs: true, setProfileUserId: vi.fn() });
  });

  it("uses the selected shared profile for the timeline request", () => {
    useHealthProfileMock.mockReturnValue({ profiles: [{ user_id: "self-1", name: "Aram", role: "owner" }, { user_id: "owner-2", name: "Maya", role: "contributor" }], profile: { user_id: "owner-2", name: "Maya", role: "contributor" }, profileUserId: "owner-2", role: "contributor", setProfileUserId: vi.fn() });
    renderPage();

    expect(useHealthTimelineMock).toHaveBeenLastCalledWith(expect.any(Object), "owner-2");
  });

  it("shows the selected owner and record author on a shared timeline", () => {
    useHealthProfileMock.mockReturnValue({
      profiles: [
        { user_id: "self-1", name: "Aram", role: "owner" },
        { user_id: "owner-2", name: "Maya", role: "contributor" },
      ],
      profile: { user_id: "owner-2", name: "Maya", role: "contributor" },
      profileUserId: "owner-2",
      role: "contributor",
      canManageBriefs: false,
      setProfileUserId: vi.fn(),
    });
    useHealthTimelineMock.mockReturnValue({
      items: [{ ...timeline[0], recorded_by: { id: "self-1", name: "Aram" } }],
      loading: false,
    });

    renderPage();

    expect(screen.getByText("Maya’s recorded week")).toBeVisible();
    expect(screen.getByText("Added by Aram")).toBeVisible();
  });

  it("shows recorded concerns by domain and links to a combined visit brief", () => {
    renderPage();

    expect(screen.getByText("Your recorded week")).toBeVisible();
    expect(screen.getByText("Headache")).toBeVisible();
    expect(screen.getByText("Anxiety")).toBeVisible();
    expect(screen.getByText("Physical")).toBeVisible();
    expect(screen.getByText("Mental")).toBeVisible();
    expect(screen.getAllByText("3 days after your recorded period ended").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "Prepare a visit brief" })).toHaveAttribute(
      "href",
      "/health/visit-brief?domain=combined",
    );
  });

  it("keeps the selected profile when preparing a shared visit brief", () => {
    useHealthProfileMock.mockReturnValue({
      profiles: [], profile: { user_id: "owner-2", name: "Maya", role: "manager" }, profileUserId: "owner-2", role: "manager", canManageBriefs: true, setProfileUserId: vi.fn(),
    });
    renderPage();

    expect(screen.getByRole("link", { name: "Prepare a visit brief" })).toHaveAttribute(
      "href",
      "/health/visit-brief?domain=combined&profile=owner-2",
    );
  });

  it("describes overlapping recorded dates without causal language", () => {
    renderPage();

    expect(screen.getByText(/recorded on the same day/i)).toBeVisible();
    expect(screen.getByText(/same day \(2026-07-22\)/i)).toBeVisible();
    expect(screen.queryByText(/caused|because|related to/i)).not.toBeInTheDocument();
  });

  it("invites domain-specific logging when no records are returned", () => {
    useHealthTimelineMock.mockReturnValue({ items: [], loading: false });
    renderPage();

    expect(screen.getByText(/no records in this range/i)).toBeVisible();
    expect(screen.getByRole("link", { name: "Physical" })).toHaveAttribute("href", "/fitness?tab=issues");
    expect(screen.getByRole("link", { name: "Mental" })).toHaveAttribute("href", "/mental-health?tab=issues");
  });

  it("shows a load error instead of inviting new logging", () => {
    useHealthTimelineMock.mockReturnValue({ items: [], loading: false, isError: true });
    renderPage();

    expect(screen.getByText(/couldn't load your health timeline/i)).toBeVisible();
    expect(screen.queryByText(/no records in this range/i)).not.toBeInTheDocument();
  });
});
