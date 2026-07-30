import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
const { createMock, updateMock, regenerateMock, useHealthIssuesMock } = vi.hoisted(() => ({ createMock: vi.fn(), updateMock: vi.fn(), regenerateMock: vi.fn(), useHealthIssuesMock: vi.fn() }));
vi.mock("../../api/health", () => ({ createVisitBrief: createMock, updateVisitBrief: updateMock, regenerateVisitBrief: regenerateMock, getHealthIssue: vi.fn() }));
vi.mock("../../hooks/useHealthIssues", () => ({ useHealthIssues: useHealthIssuesMock }));
import { HealthVisitBrief } from "../../pages/HealthVisitBrief";

const brief = { id: "brief", domain: "physical" as const, title: null, appointment_date: null, date_from: "2026-07-01", date_to: "2026-07-25", issue_ids: ["pain"], include_period_overlap: false, include_interventions: false, include_excerpts: false, excerpt_occurrence_ids: [], image_attachment_ids: [], help_note: null, content_text: "Generated", created_at: "", updated_at: "" };
describe("HealthVisitBrief", () => {
  beforeEach(() => {
    useHealthIssuesMock.mockImplementation((domain: string) => ({ issues: [{ id: `${domain}-pain`, domain, display_name: domain === "physical" ? "Migraine" : "Stress", normalized_name: "pain", primary_category: "Pain", merged_into_id: null, status: "open", resolved_at: null, created_at: "", updated_at: "", first_reported_date: null, latest_reported_date: null, reported_day_count: 0, observed_runs: [], period_overlap: null }], loading: false, getIssue: vi.fn() }));
  });

  it("persists edits and only replaces text after confirmed regeneration", async () => {
    createMock.mockResolvedValue(brief); updateMock.mockResolvedValue(brief); regenerateMock.mockResolvedValue({ ...brief, content_text: "Regenerated" });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<MemoryRouter initialEntries={["/health/visit-brief?domain=physical"]}><HealthVisitBrief /></MemoryRouter>);
    fireEvent.click(screen.getByRole("checkbox", { name: "Migraine" }));
    fireEvent.click(screen.getByRole("button", { name: "Create brief" }));
    expect(await screen.findByLabelText("Brief content")).toHaveValue("Generated");
    fireEvent.change(screen.getByLabelText("Brief content"), { target: { value: "My edits" } });
    fireEvent.blur(screen.getByLabelText("Brief content"));
    await waitFor(() => expect(updateMock).toHaveBeenCalledWith("brief", { content_text: "My edits" }));
    fireEvent.click(screen.getByRole("button", { name: "Regenerate brief" }));
    expect(await screen.findByLabelText("Brief content")).toHaveValue("Regenerated");
    expect(screen.getByRole("button", { name: "Regenerate brief" })).toHaveClass("print:hidden");
  });

  it("groups combined concerns and only submits deliberately selected IDs", async () => {
    createMock.mockResolvedValue(brief);
    render(<MemoryRouter initialEntries={["/health/visit-brief?domain=combined"]}><HealthVisitBrief /></MemoryRouter>);

    expect(screen.getByRole("heading", { name: "Open physical concerns" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "Open mental concerns" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Create brief" })).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: "Migraine" }));
    fireEvent.click(screen.getByRole("button", { name: "Create brief" }));
    await waitFor(() => expect(createMock).toHaveBeenCalledWith(expect.objectContaining({ domain: "combined", issue_ids: ["physical-pain"] })));
  });

  it("shows a concern-load error instead of an empty builder", () => {
    const refetch = vi.fn();
    useHealthIssuesMock.mockReturnValue({ issues: [], loading: false, isError: true, refetch, getIssue: vi.fn() });
    render(<MemoryRouter initialEntries={["/health/visit-brief?domain=physical"]}><HealthVisitBrief /></MemoryRouter>);

    expect(screen.getByText(/couldn't load open concerns/i)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Create brief" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledOnce();
  });
});
