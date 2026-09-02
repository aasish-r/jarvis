import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { useHealthTimelineMock, useHealthProfileMock } = vi.hoisted(() => ({ useHealthTimelineMock: vi.fn(), useHealthProfileMock: vi.fn() }));
vi.mock("../../hooks/useHealthTimeline", () => ({ useHealthTimeline: useHealthTimelineMock }));
vi.mock("../../contexts/HealthProfileContext", () => ({ useHealthProfile: useHealthProfileMock }));

import { WholeHealth } from "../../pages/WholeHealth";

const timeline = [
  { item_type: "occurrence" as const, occurrence_id: "open-1", issue_id: "headache", issue_name: "Headache", domain: "physical" as const, start_date: "2026-07-20", end_date: "2026-07-22", severity: 2, context: null, issue_status: "open" as const, cycle_timing: "3 days after your recorded period ended" },
  { item_type: "occurrence" as const, occurrence_id: "resolved-1", issue_id: "resolved", issue_name: "Resolved headache", domain: "physical" as const, start_date: "2026-07-18", end_date: "2026-07-19", severity: 1, context: null, issue_status: "resolved" as const },
  { item_type: "period" as const, period_id: "period-1", start_date: "2026-07-21", end_date: "2026-07-23", flow_summary: "medium to light" },
];

function renderPage() { return render(<MemoryRouter><WholeHealth /></MemoryRouter>); }

describe("WholeHealth", () => {
  beforeEach(() => {
    useHealthTimelineMock.mockReturnValue({ items: timeline, loading: false });
    useHealthProfileMock.mockReturnValue({ profiles: [], role: "owner", canAdd: true, canAddPeriod: true, canViewPeriod: true, canManageBriefs: true, setProfileUserId: vi.fn() });
  });

  it("shows open concerns and compact period spans by default", () => {
    renderPage();
    expect(screen.getByText("Period")).toBeVisible();
    expect(screen.getByText("Headache")).toBeVisible();
    expect(screen.queryByText("Resolved headache")).not.toBeInTheDocument();
    expect(useHealthTimelineMock).toHaveBeenLastCalledWith(expect.objectContaining({ status: "open" }), undefined);
    expect(screen.getByText("Cycle at onset")).toBeVisible();
  });

  it("moves resolved concerns to archive without removing periods", async () => {
    renderPage();
    fireEvent.click(screen.getByRole("link", { name: /view archive/i }));
    expect(screen.getByText("Resolved headache")).toBeVisible();
    expect(screen.getByText("Period")).toBeVisible();
    expect(screen.queryByText("Headache")).not.toBeInTheDocument();
    expect(useHealthTimelineMock).toHaveBeenLastCalledWith(expect.objectContaining({ status: "resolved" }), undefined);
  });

  it("uses the selected shared profile for the timeline request", () => {
    useHealthProfileMock.mockReturnValue({ profiles: [], profile: { user_id: "owner-2", name: "Maya", role: "contributor" }, profileUserId: "owner-2", role: "contributor", canViewPeriod: true, canAdd: true, canAddPeriod: true, canManageBriefs: false, setProfileUserId: vi.fn() });
    renderPage();
    expect(useHealthTimelineMock).toHaveBeenLastCalledWith(expect.any(Object), "owner-2");
    expect(screen.getByRole("heading", { name: "Maya’s health record" })).toBeVisible();
  });

  it("only renders cycle timing when it is returned", () => {
    useHealthTimelineMock.mockReturnValue({ items: timeline.map((item) => item.item_type === "occurrence" ? { ...item, cycle_timing: null } : item), loading: false });
    renderPage();
    expect(screen.queryByText("Cycle at onset")).not.toBeInTheDocument();
  });

  it("shows an error instead of the empty state", () => {
    useHealthTimelineMock.mockReturnValue({ items: [], loading: false, isError: true });
    renderPage();
    expect(screen.getByText(/couldn’t load your health timeline/i)).toBeVisible();
    expect(screen.queryByText(/no records in this range/i)).not.toBeInTheDocument();
  });
});
