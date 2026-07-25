import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { useHealthIssuesMock } = vi.hoisted(() => ({ useHealthIssuesMock: vi.fn() }));
vi.mock("../../hooks/useHealthIssues", () => ({ useHealthIssues: useHealthIssuesMock }));
vi.mock("../../api/health", () => ({ createHealthOccurrence: vi.fn(), findExactHealthIssue: vi.fn().mockResolvedValue([]) }));
vi.mock("../../api/comments", () => ({}));
import { HealthIssuesTab } from "../../components/HealthIssuesTab";

describe("HealthIssuesTab", () => {
  it("passes compact date and fixed category filters to the domain query", async () => {
    useHealthIssuesMock.mockReturnValue({ issues: [], loading: false, refresh: vi.fn() });
    render(<HealthIssuesTab domain="physical" />);

    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-01-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Pain" }));
    expect(useHealthIssuesMock).toHaveBeenLastCalledWith("physical", { date_from: "2026-01-01", category: "Pain" });
    expect(screen.getByRole("link", { name: "Prepare visit brief" })).toHaveAttribute("href", "/health/visit-brief?domain=physical");
  });
});
