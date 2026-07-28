import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
const { createMock, updateMock, regenerateMock } = vi.hoisted(() => ({ createMock: vi.fn(), updateMock: vi.fn(), regenerateMock: vi.fn() }));
vi.mock("../../api/health", () => ({ createVisitBrief: createMock, updateVisitBrief: updateMock, regenerateVisitBrief: regenerateMock, getHealthIssue: vi.fn() }));
vi.mock("../../hooks/useHealthIssues", () => ({ useHealthIssues: () => ({ issues: [{ id: "pain", domain: "physical", display_name: "Migraine", normalized_name: "migraine", primary_category: "Pain", merged_into_id: null, created_at: "", updated_at: "", first_reported_date: null, latest_reported_date: null, reported_day_count: 0, observed_runs: [], period_overlap: null }], loading: false, getIssue: vi.fn() }) }));
import { HealthVisitBrief } from "../../pages/HealthVisitBrief";

const brief = { id: "brief", domain: "physical" as const, title: null, appointment_date: null, date_from: "2026-07-01", date_to: "2026-07-25", issue_ids: ["pain"], include_period_overlap: false, include_interventions: false, include_excerpts: false, excerpt_occurrence_ids: [], image_attachment_ids: [], help_note: null, content_text: "Generated", created_at: "", updated_at: "" };
describe("HealthVisitBrief", () => {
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
});
