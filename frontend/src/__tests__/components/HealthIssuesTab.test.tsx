import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { useHealthIssuesMock } = vi.hoisted(() => ({ useHealthIssuesMock: vi.fn() }));
vi.mock("../../hooks/useHealthIssues", () => ({ useHealthIssues: useHealthIssuesMock }));
vi.mock("../../api/health", () => ({ createHealthOccurrence: vi.fn(), findExactHealthIssue: vi.fn().mockResolvedValue([]) }));
vi.mock("../../api/comments", () => ({}));
vi.mock("../../components/HealthIssueCard", () => ({ HealthIssueCard: ({ issue }: { issue: { display_name: string } }) => <div>{issue.display_name}</div> }));
import { HealthIssuesTab } from "../../components/HealthIssuesTab";

describe("HealthIssuesTab", () => {
  it("derives category chips from fetched issues and filters them without sending category to the query", async () => {
    useHealthIssuesMock.mockReturnValue({ issues: [
      { id: "migraine", domain: "physical", display_name: "Migraine", primary_category: "Neurological" },
      { id: "knee", domain: "physical", display_name: "Knee pain", primary_category: "Mobility" },
    ], loading: false, refresh: vi.fn() });
    render(<HealthIssuesTab domain="physical" />);

    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-01-01" } });
    expect(screen.getByRole("button", { name: "Neurological" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Mobility" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Mobility" }));
    expect(useHealthIssuesMock).toHaveBeenLastCalledWith("physical", { date_from: "2026-01-01" });
    expect(screen.getByText("Knee pain")).toBeVisible();
    expect(screen.queryByText("Migraine")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mobility" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "All" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("link", { name: "Prepare visit brief" })).toHaveAttribute("href", "/health/visit-brief?domain=physical");
  });

  it("keeps resolved concerns reachable after clearing a stale category", () => {
    useHealthIssuesMock.mockImplementation((_domain, filters) => ({ issues: filters.status === "resolved" ? [
      { id: "resolved", domain: "physical", display_name: "Resolved migraine", primary_category: "Pain" },
    ] : [
      { id: "mobility", domain: "physical", display_name: "Knee pain", primary_category: "Mobility" },
    ], loading: false, refresh: vi.fn() }));
    render(<HealthIssuesTab domain="physical" />);

    fireEvent.click(screen.getByRole("button", { name: "Mobility" }));
    expect(screen.getByRole("link", { name: "Resolved concerns" })).toBeVisible();
    fireEvent.click(screen.getByRole("link", { name: "Resolved concerns" }));
    expect(useHealthIssuesMock).toHaveBeenLastCalledWith("physical", { status: "resolved" });
    expect(screen.getByText("Resolved migraine")).toBeVisible();
  });

  it("shows an issue-load error instead of the empty state", () => {
    const refetch = vi.fn();
    useHealthIssuesMock.mockReturnValue({ issues: [], loading: false, isError: true, refetch, refresh: vi.fn() });
    render(<HealthIssuesTab domain="physical" />);

    expect(screen.getByText(/couldn't load issues/i)).toBeVisible();
    expect(screen.queryByText("No issues in this range.")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledOnce();
  });
});
