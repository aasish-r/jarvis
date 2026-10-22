import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const {
  listMergeCandidatesMock,
  mergeHealthIssueMock,
  reverseHealthIssueMergeMock,
  useHealthProfileMock,
} = vi.hoisted(() => ({
  listMergeCandidatesMock: vi.fn(),
  mergeHealthIssueMock: vi.fn(),
  reverseHealthIssueMergeMock: vi.fn(),
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../api/health", () => ({
  createHealthApi: (profileUserId?: string) => ({
    profileUserId,
    listMergeCandidates: (id: string, params: unknown) =>
      profileUserId
        ? listMergeCandidatesMock(id, params, profileUserId)
        : listMergeCandidatesMock(id, params),
    mergeHealthIssue: (id: string, payload: unknown) =>
      profileUserId
        ? mergeHealthIssueMock(id, payload, profileUserId)
        : mergeHealthIssueMock(id, payload),
    reverseHealthIssueMerge: (id: string) =>
      profileUserId
        ? reverseHealthIssueMergeMock(id, profileUserId)
        : reverseHealthIssueMergeMock(id),
  }),
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));
import { HealthMergeDialog } from "../../components/HealthMergeDialog";

const issue = {
  id: "source",
  domain: "mental" as const,
  display_name: "Stress",
  normalized_name: "stress",
  primary_category: "Mood and emotions",
  merged_into_id: null,
  created_at: "",
  updated_at: "",
  first_reported_date: "2026-01-01",
  latest_reported_date: "2026-01-04",
  reported_day_count: 3,
  observed_runs: [],
  period_overlap: null,
};

describe("HealthMergeDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useHealthProfileMock.mockReturnValue({ role: "owner" });
    listMergeCandidatesMock.mockResolvedValue([
      {
        ...issue,
        id: "mental",
        display_name: "Anxiety",
        primary_category: "Anxiety and stress",
        first_reported_date: "2026-01-02",
        latest_reported_date: "2026-01-05",
        reported_day_count: 4,
        recent_excerpts: ["Could not settle"],
      },
      {
        ...issue,
        id: "physical",
        domain: "physical",
        display_name: "Pain",
        primary_category: "Pain",
        recent_excerpts: ["Should never render"],
      },
    ]);
    mergeHealthIssueMock.mockResolvedValue({ id: "merge-1" });
    reverseHealthIssueMergeMock.mockResolvedValue({});
  });

  it("hides candidate excerpts for a shared manager", async () => {
    useHealthProfileMock.mockReturnValue({
      profile: { user_id: "owner-2", name: "Maya", role: "manager" },
      role: "manager",
    });
    render(
      <HealthMergeDialog
        issue={issue}
        onClose={() => {}}
        onChanged={() => {}}
      />,
    );

    expect(await screen.findByText(/Anxiety.*4 reported days/)).toBeVisible();
    expect(screen.queryByText("Could not settle")).not.toBeInTheDocument();
  });

  it("shows only same-domain candidates and merges with an inferred category", async () => {
    render(
      <HealthMergeDialog
        issue={issue}
        onClose={() => {}}
        onChanged={() => {}}
      />,
    );

    expect(
      await screen.findByText(
        /Anxiety.*Anxiety and stress.*first 2026-01-02.*latest 2026-01-05.*4 reported days/,
      ),
    ).toBeVisible();
    expect(screen.getByText("Could not settle")).toBeVisible();
    expect(screen.queryByText("Should never render")).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Category" })).toHaveValue(
      "Mood and emotions",
    );

    fireEvent.click(screen.getByRole("radio", { name: /Anxiety/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "Category" }), {
      target: { value: "Work-related anxiety" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Merge issues" }));
    expect(mergeHealthIssueMock).toHaveBeenCalledWith(
      "source",
      expect.objectContaining({
        destination_issue_id: "mental",
        primary_category: "Work-related anxiety",
      }),
    );
    expect(screen.getByText(/All occurrences remain preserved/)).toBeVisible();

    fireEvent.click(
      await screen.findByRole("button", { name: "Reverse merge" }),
    );
    await waitFor(() =>
      expect(reverseHealthIssueMergeMock).toHaveBeenCalledWith("merge-1"),
    );
  });

  it("has modal semantics and closes on Escape", async () => {
    const onClose = vi.fn();
    render(
      <HealthMergeDialog
        issue={issue}
        onClose={onClose}
        onChanged={() => {}}
      />,
    );

    expect(
      screen.getByRole("dialog", { name: "Merge health issues" }),
    ).toHaveAttribute("aria-modal", "true");
    await screen.findByText(/Anxiety.*Anxiety and stress/);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledOnce();
  });
});
