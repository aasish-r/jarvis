import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { useHealthTimelineMock, useHealthCycleRailMock, useHealthProfileMock } =
  vi.hoisted(() => ({
    useHealthTimelineMock: vi.fn(),
    useHealthCycleRailMock: vi.fn(),
    useHealthProfileMock: vi.fn(),
  }));
vi.mock("../../hooks/useHealthTimeline", () => ({
  useHealthTimeline: useHealthTimelineMock,
}));
vi.mock("../../hooks/useHealthCycleRail", () => ({
  useHealthCycleRail: useHealthCycleRailMock,
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));

import { WholeHealth } from "../../pages/WholeHealth";

const timeline = [
  {
    item_type: "occurrence" as const,
    occurrence_id: "open-1",
    issue_id: "headache",
    issue_name: "Headache",
    domain: "physical" as const,
    start_date: "2026-08-29",
    end_date: null,
    severity: 2,
    context: null,
    issue_status: "open" as const,
  },
  {
    item_type: "occurrence" as const,
    occurrence_id: "resolved-1",
    issue_id: "resolved",
    issue_name: "Resolved headache",
    domain: "physical" as const,
    start_date: "2026-07-18",
    end_date: "2026-07-19",
    severity: 1,
    context: null,
    issue_status: "resolved" as const,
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
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-09-04T12:00:00"));
    useHealthTimelineMock.mockReturnValue({ items: timeline, loading: false });
    useHealthCycleRailMock.mockReturnValue({
      rail: {
        recorded: [{ start_date: "2026-08-30", end_date: "2026-09-01" }],
        estimate: {
          start_date: "2026-09-02",
          end_date: "2026-09-04",
          late_days: 2,
        },
      },
      loading: false,
      isError: false,
    });
    useHealthProfileMock.mockReturnValue({
      profiles: [],
      role: "owner",
      canAdd: true,
      canAddPeriod: true,
      canViewPeriod: true,
      canManageBriefs: true,
      setProfileUserId: vi.fn(),
    });
  });

  afterEach(() => vi.useRealTimers());

  it("shows cycle context only in the rail", () => {
    renderPage();
    expect(
      screen.getAllByRole("heading", { name: /cycle context/i })[0],
    ).toBeVisible();
    expect(
      screen.getAllByText("Recorded 2026-08-30 – 2026-09-01")[0],
    ).toBeVisible();
    expect(screen.getByText("Estimated from recorded history")).toBeVisible();
    expect(
      screen.getAllByText("Estimated start passed by 2 days")[0],
    ).toBeVisible();
    expect(screen.getByText("1 day before recorded period")).toBeVisible();
    expect(screen.getByText("Headache")).toBeVisible();
    expect(screen.queryByText("Resolved headache")).not.toBeInTheDocument();
    expect(useHealthTimelineMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ status: "open" }),
    );
    expect(screen.queryByText(/cycle at onset/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^period$/i)).not.toBeInTheDocument();
  });

  it("moves resolved concerns to archive", async () => {
    renderPage();
    fireEvent.click(screen.getByRole("link", { name: /view archive/i }));
    expect(screen.getByText("Resolved headache")).toBeVisible();
    expect(screen.queryByText("Headache")).not.toBeInTheDocument();
    expect(useHealthTimelineMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ status: "resolved" }),
    );
  });

  it("renders the selected shared profile's record", () => {
    useHealthProfileMock.mockReturnValue({
      profiles: [],
      profile: { user_id: "owner-2", name: "Maya", role: "contributor" },
      profileUserId: "owner-2",
      role: "contributor",
      canViewPeriod: true,
      canAdd: true,
      canAddPeriod: true,
      canManageBriefs: false,
      setProfileUserId: vi.fn(),
    });
    renderPage();
    expect(useHealthTimelineMock).toHaveBeenLastCalledWith(expect.any(Object));
    expect(
      screen.getByRole("heading", { name: "Maya’s health record" }),
    ).toBeVisible();
  });

  it("shows the quiet connection guidance for an authorized empty rail", () => {
    useHealthCycleRailMock.mockReturnValue({
      rail: { recorded: [], estimate: null },
      loading: false,
      isError: false,
    });
    renderPage();
    expect(
      screen.getAllByText(/connect health connect for cycle context/i)[0],
    ).toBeVisible();
  });

  it("renders only an expected-start marker when no estimate end is available", () => {
    useHealthCycleRailMock.mockReturnValue({
      rail: {
        recorded: [],
        estimate: { start_date: "2026-09-03", end_date: null, late_days: 0 },
      },
      loading: false,
      isError: false,
    });
    renderPage();
    expect(screen.getAllByText("Expected start 2026-09-03")[0]).toBeVisible();
  });

  it("keeps rail errors factual and retry-safe", () => {
    useHealthCycleRailMock.mockReturnValue({
      rail: undefined,
      loading: false,
      isError: true,
    });
    renderPage();
    expect(
      screen.getAllByText(/cycle context could not be refreshed/i)[0],
    ).toBeVisible();
  });

  it("hides cycle context completely without period access", () => {
    useHealthProfileMock.mockReturnValue({
      profiles: [],
      role: "viewer",
      canAdd: false,
      canViewPeriod: false,
      canManageBriefs: false,
      setProfileUserId: vi.fn(),
    });
    renderPage();
    expect(
      screen.queryByRole("heading", { name: /cycle context/i }),
    ).not.toBeInTheDocument();
    expect(useHealthCycleRailMock).toHaveBeenLastCalledWith(
      expect.any(String),
      expect.any(String),
      false,
    );
  });

  it("shows an error instead of the empty state", () => {
    useHealthTimelineMock.mockReturnValue({
      items: [],
      loading: false,
      isError: true,
    });
    renderPage();
    expect(
      screen.getByText(/couldn’t load your health timeline/i),
    ).toBeVisible();
    expect(
      screen.queryByText(/no records in this range/i),
    ).not.toBeInTheDocument();
  });
});
