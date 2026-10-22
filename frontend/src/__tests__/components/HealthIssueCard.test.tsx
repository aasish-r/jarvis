import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const {
  getHealthIssueMock,
  patchHealthAttachmentMock,
  resolveHealthIssueMock,
  reopenHealthIssueMock,
  useHealthProfileMock,
} = vi.hoisted(() => ({
  getHealthIssueMock: vi.fn(),
  patchHealthAttachmentMock: vi.fn(),
  resolveHealthIssueMock: vi.fn(),
  reopenHealthIssueMock: vi.fn(),
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../api/health", () => ({
  createHealthApi: (profileUserId?: string) => ({
    profileUserId,
    getHealthIssue: (id: string, params: unknown) =>
      profileUserId
        ? getHealthIssueMock(id, params, profileUserId)
        : getHealthIssueMock(id, params),
    patchHealthAttachment: (id: string, patch: unknown) =>
      profileUserId
        ? patchHealthAttachmentMock(id, patch, profileUserId)
        : patchHealthAttachmentMock(id, patch),
    resolveHealthIssue: (id: string) =>
      profileUserId
        ? resolveHealthIssueMock(id, profileUserId)
        : resolveHealthIssueMock(id),
    reopenHealthIssue: (id: string) =>
      profileUserId
        ? reopenHealthIssueMock(id, profileUserId)
        : reopenHealthIssueMock(id),
  }),
}));
vi.mock("../../api/comments", () => ({
  viewUrl: vi.fn().mockResolvedValue({ url: "https://image" }),
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));
vi.mock("../../components/HealthMergeDialog", () => ({
  HealthMergeDialog: () => (
    <div role="dialog" aria-label="Merge health issues" />
  ),
}));
import { HealthIssueCard } from "../../components/HealthIssueCard";

const issue = {
  id: "1",
  domain: "physical" as const,
  display_name: "Pain",
  normalized_name: "pain",
  primary_category: "Pain",
  merged_into_id: null,
  created_at: "",
  updated_at: "",
  first_reported_date: "2026-01-01",
  latest_reported_date: "2026-01-02",
  reported_day_count: 2,
  observed_runs: [["2026-01-01", "2026-01-02"]] as [string, string][],
  period_overlap: {
    reported_days: 2,
    overlap_days: 1,
    overlap_dates: ["2026-01-02"],
  },
};

describe("HealthIssueCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useHealthProfileMock.mockReturnValue({
      role: "owner",
      canManageRecords: true,
    });
    getHealthIssueMock.mockResolvedValue({
      ...issue,
      occurrences: [
        {
          id: "occurrence",
          issue_id: "1",
          start_date: "2026-01-01",
          end_date: null,
          time_of_day: null,
          duration_text: null,
          severity: null,
          body_area: null,
          impact: null,
          accompanying: null,
          user_context: null,
          things_tried: null,
          reported_response: null,
          note: null,
          source_type: "direct",
          source_journal_id: null,
          source_suggestion_id: null,
          source_excerpt: "Journal excerpt",
          attachments: [
            {
              id: "link",
              attachment_id: "attachment",
              caption: null,
              body_area_note: null,
              created_at: "",
            },
          ],
          created_at: "",
          updated_at: "",
        },
      ],
    });
    patchHealthAttachmentMock.mockResolvedValue({});
  });

  it("hides journal excerpts in a shared profile", async () => {
    useHealthProfileMock.mockReturnValue({
      profile: { user_id: "owner-2", name: "Maya", role: "manager" },
      role: "manager",
      canManageRecords: true,
    });
    render(<HealthIssueCard issue={issue} />);

    fireEvent.click(screen.getByRole("button", { name: /Pain/ }));

    expect(
      await screen.findByText("Body area: not recorded · Impact: not recorded"),
    ).toBeVisible();
    expect(screen.queryByText("Journal excerpt")).not.toBeInTheDocument();
  });

  it("expands factual history and saves editable attachment metadata", async () => {
    render(<HealthIssueCard issue={issue} />);

    expect(screen.getByText(/2 unique days.*latest 2026-01-02/)).toBeVisible();
    expect(screen.getByText("Observed 2026-01-01–2026-01-02")).toBeVisible();
    expect(screen.getByText("Period overlap: 1 days")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Pain/ }));

    expect(
      await screen.findByText("Body area: not recorded · Impact: not recorded"),
    ).toBeVisible();
    expect(screen.getByText("Journal excerpt")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Attachment caption"), {
      target: { value: "Left ankle" },
    });
    fireEvent.change(screen.getByLabelText("Attachment body area"), {
      target: { value: "ankle" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Save attachment details" }),
    );
    expect(patchHealthAttachmentMock).toHaveBeenCalledWith("link", {
      caption: "Left ankle",
      body_area_note: "ankle",
    });
  });

  it("opens the manual merge dialog", async () => {
    render(<HealthIssueCard issue={issue} />);

    fireEvent.click(screen.getByRole("button", { name: "Merge or reverse" }));

    expect(
      await screen.findByRole("dialog", { name: "Merge health issues" }),
    ).toBeVisible();
  });

  it("resolves an open concern and reopens a resolved concern", async () => {
    resolveHealthIssueMock.mockResolvedValue({});
    reopenHealthIssueMock.mockResolvedValue({});
    const onChanged = vi.fn();
    const { rerender } = render(
      <HealthIssueCard
        issue={{ ...issue, status: "open", resolved_at: null }}
        onChanged={onChanged}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Mark as resolved" }));
    expect(resolveHealthIssueMock).toHaveBeenCalledWith("1");

    rerender(
      <HealthIssueCard
        issue={{ ...issue, status: "resolved", resolved_at: "2026-01-03" }}
        onChanged={onChanged}
      />,
    );
    expect(screen.getByText("Resolved 2026-01-03")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Reopen concern" }));
    expect(reopenHealthIssueMock).toHaveBeenCalledWith("1");
  });
});
