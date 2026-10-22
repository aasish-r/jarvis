import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { useHealthIssuesMock, useHealthProfileMock } = vi.hoisted(() => ({
  useHealthIssuesMock: vi.fn(),
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../hooks/useHealthIssues", () => ({
  useHealthIssues: useHealthIssuesMock,
}));
vi.mock("../../api/health", () => ({
  createHealthApi: (profileUserId?: string) => ({
    profileUserId,
    createHealthOccurrence: vi.fn(),
    extractHealthQuickAdd: vi.fn().mockResolvedValue({}),
    findExactHealthIssue: vi.fn().mockResolvedValue([]),
    errorMessage: vi.fn().mockReturnValue("Couldn’t save"),
  }),
}));
vi.mock("../../api/comments", () => ({}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));
vi.mock("../../components/HealthIssueCard", () => ({
  HealthIssueCard: ({
    issue,
    canManageRecords,
  }: {
    issue: { display_name: string };
    canManageRecords?: boolean;
  }) => (
    <>
      {issue.display_name}
      {canManageRecords && <button type="button">Mark as resolved</button>}
    </>
  ),
}));
import { HealthIssuesTab } from "../../components/HealthIssuesTab";

describe("HealthIssuesTab", () => {
  beforeEach(() => {
    useHealthProfileMock.mockReturnValue({
      profiles: [],
      profileUserId: undefined,
      profile: { user_id: "self-1", name: "Aram", role: "owner" },
      role: "owner",
      canAdd: true,
      canManageRecords: true,
      canManageBriefs: true,
    });
  });
  it("derives category chips from fetched issues and filters them without sending category to the query", async () => {
    useHealthIssuesMock.mockReturnValue({
      issues: [
        {
          id: "migraine",
          domain: "physical",
          display_name: "Migraine",
          primary_category: "Neurological",
        },
        {
          id: "knee",
          domain: "physical",
          display_name: "Knee pain",
          primary_category: "Mobility",
        },
      ],
      loading: false,
      refresh: vi.fn(),
    });
    render(<HealthIssuesTab domain="physical" />);

    fireEvent.change(screen.getByLabelText("From"), {
      target: { value: "2026-01-01" },
    });
    expect(screen.getByRole("button", { name: "Neurological" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Mobility" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Mobility" }));
    expect(useHealthIssuesMock).toHaveBeenLastCalledWith(
      "physical",
      { date_from: "2026-01-01" },
      true,
    );
    expect(screen.getByText("Knee pain")).toBeVisible();
    expect(screen.queryByText("Migraine")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mobility" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "All" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(
      screen.getByRole("link", { name: "Prepare visit brief" }),
    ).toHaveAttribute("href", "/health/visit-brief?domain=physical");
  });

  it("keeps the selected profile when preparing a shared visit brief", () => {
    useHealthProfileMock.mockReturnValue({
      profiles: [],
      profileUserId: "owner-2",
      profile: { user_id: "owner-2", name: "Maya", role: "manager" },
      role: "manager",
      canAdd: true,
      canManageRecords: true,
      canManageBriefs: true,
    });
    useHealthIssuesMock.mockReturnValue({
      issues: [],
      loading: false,
      refresh: vi.fn(),
    });
    render(<HealthIssuesTab domain="physical" />);

    expect(
      screen.getByRole("link", { name: "Prepare visit brief" }),
    ).toHaveAttribute(
      "href",
      "/health/visit-brief?domain=physical&profile=owner-2",
    );
  });

  it("keeps resolved concerns reachable after clearing a stale category", () => {
    useHealthIssuesMock.mockImplementation((_domain, filters) => ({
      issues:
        filters.status === "resolved"
          ? [
              {
                id: "resolved",
                domain: "physical",
                display_name: "Resolved migraine",
                primary_category: "Pain",
              },
            ]
          : [
              {
                id: "mobility",
                domain: "physical",
                display_name: "Knee pain",
                primary_category: "Mobility",
              },
            ],
      loading: false,
      refresh: vi.fn(),
    }));
    render(<HealthIssuesTab domain="physical" />);

    fireEvent.click(screen.getByRole("button", { name: "Mobility" }));
    expect(
      screen.getByRole("link", { name: "Resolved concerns" }),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("link", { name: "Resolved concerns" }));
    expect(useHealthIssuesMock).toHaveBeenLastCalledWith(
      "physical",
      { status: "resolved" },
      true,
    );
    expect(screen.getByText("Resolved migraine")).toBeVisible();
  });

  it("shows an issue-load error instead of the empty state", () => {
    const refetch = vi.fn();
    useHealthIssuesMock.mockReturnValue({
      issues: [],
      loading: false,
      isError: true,
      refetch,
      refresh: vi.fn(),
    });
    render(<HealthIssuesTab domain="physical" />);

    expect(screen.getByText(/couldn't load issues/i)).toBeVisible();
    expect(
      screen.queryByText("No issues in this range."),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledOnce();
  });

  it("hides record-management actions from a contributor", async () => {
    useHealthProfileMock.mockReturnValue({
      profiles: [
        { user_id: "self-1", name: "Aram", role: "owner" },
        { user_id: "owner-2", name: "Maya", role: "contributor" },
      ],
      profileUserId: "owner-2",
      profile: { user_id: "owner-2", name: "Maya", role: "contributor" },
      role: "contributor",
      canAdd: true,
      canManageRecords: false,
      canManageBriefs: false,
    });
    useHealthIssuesMock.mockReturnValue({
      issues: [
        {
          id: "migraine",
          domain: "physical",
          display_name: "Migraine",
          primary_category: "Neurological",
        },
      ],
      loading: false,
      isError: false,
      refresh: vi.fn(),
    });

    render(<HealthIssuesTab domain="physical" />);

    expect(useHealthIssuesMock).toHaveBeenLastCalledWith("physical", {}, true);
    expect(
      screen.queryByRole("button", { name: /mark as resolved/i }),
    ).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("What are you noticing?"), {
      target: { value: "Headache" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));
    expect(
      await screen.findByRole("button", { name: /save issue/i }),
    ).toBeVisible();
  });
});
