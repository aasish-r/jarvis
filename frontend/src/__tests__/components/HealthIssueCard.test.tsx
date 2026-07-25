import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { getHealthIssueMock, patchHealthAttachmentMock, listMergeCandidatesMock, mergeHealthIssueMock, reverseHealthIssueMergeMock } = vi.hoisted(() => ({ getHealthIssueMock: vi.fn(), patchHealthAttachmentMock: vi.fn(), listMergeCandidatesMock: vi.fn(), mergeHealthIssueMock: vi.fn(), reverseHealthIssueMergeMock: vi.fn() }));
vi.mock("../../api/health", () => ({
  getHealthIssue: getHealthIssueMock,
  patchHealthAttachment: patchHealthAttachmentMock,
  listMergeCandidates: listMergeCandidatesMock,
  mergeHealthIssue: mergeHealthIssueMock,
  reverseHealthIssueMerge: reverseHealthIssueMergeMock,
}));
vi.mock("../../api/comments", () => ({ viewUrl: vi.fn().mockResolvedValue({ url: "https://image" }) }));
import { HealthIssueCard } from "../../components/HealthIssueCard";

const issue = { id: "1", domain: "physical" as const, display_name: "Pain", normalized_name: "pain", primary_category: "Pain", merged_into_id: null, created_at: "", updated_at: "", first_reported_date: "2026-01-01", latest_reported_date: "2026-01-02", reported_day_count: 2, observed_runs: [["2026-01-01", "2026-01-02"]] as [string, string][], period_overlap: { reported_days: 2, overlap_days: 1, overlap_dates: ["2026-01-02"] } };

describe("HealthIssueCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getHealthIssueMock.mockResolvedValue({ ...issue, occurrences: [{ id: "occurrence", issue_id: "1", start_date: "2026-01-01", end_date: null, time_of_day: null, duration_text: null, severity: null, body_area: null, impact: null, accompanying: null, user_context: null, things_tried: null, reported_response: null, note: null, source_type: "direct", source_journal_id: null, source_suggestion_id: null, source_excerpt: "Journal excerpt", attachments: [{ id: "link", attachment_id: "attachment", caption: null, body_area_note: null, created_at: "" }], created_at: "", updated_at: "" }] });
    patchHealthAttachmentMock.mockResolvedValue({});
    listMergeCandidatesMock.mockResolvedValue([{ ...issue, id: "destination", display_name: "Tension", recent_excerpts: [] }]);
    mergeHealthIssueMock.mockResolvedValue({ id: "merge-1" });
    reverseHealthIssueMergeMock.mockResolvedValue({});
  });

  it("expands factual history and saves editable attachment metadata", async () => {
    render(<HealthIssueCard issue={issue} />);

    expect(screen.getByText(/2 unique days.*latest 2026-01-02/)).toBeVisible();
    expect(screen.getByText("Observed 2026-01-01–2026-01-02")).toBeVisible();
    expect(screen.getByText("Period overlap: 1 days")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Pain/ }));

    expect(await screen.findByText("Body area: not recorded · Impact: not recorded")).toBeVisible();
    expect(screen.getByText("Journal excerpt")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Attachment caption"), { target: { value: "Left ankle" } });
    fireEvent.change(screen.getByLabelText("Attachment body area"), { target: { value: "ankle" } });
    fireEvent.click(screen.getByRole("button", { name: "Save attachment details" }));
    expect(patchHealthAttachmentMock).toHaveBeenCalledWith("link", { caption: "Left ankle", body_area_note: "ankle" });
  });

  it("defers mapped-list removal until the merge dialog closes", async () => {
    function Parent() {
      const [issues, setIssues] = useState([issue]);
      return <>{issues.map((item) => <HealthIssueCard key={item.id} issue={item} onChanged={() => setIssues([])} />)}</>;
    }
    render(<Parent />);

    fireEvent.click(screen.getByRole("button", { name: "Merge or reverse" }));
    fireEvent.click(await screen.findByRole("radio", { name: /Tension/ }));
    fireEvent.click(screen.getByRole("button", { name: "Merge issues" }));

    expect(await screen.findByRole("button", { name: "Reverse merge" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Reverse merge" }));
    expect(reverseHealthIssueMergeMock).toHaveBeenCalledWith("merge-1");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Merge or reverse" })).not.toBeInTheDocument());
  });
});
