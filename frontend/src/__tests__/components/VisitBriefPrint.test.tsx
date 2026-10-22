import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
vi.mock("../../components/AttachmentThumb", () => ({
  AttachmentThumb: ({ onClick }: { onClick?: () => void }) => (
    <button onClick={onClick}>Image</button>
  ),
}));
vi.mock("../../components/AttachmentLightbox", () => ({
  AttachmentLightbox: () => <div>Preview</div>,
}));
import { VisitBriefPrint } from "../../components/VisitBriefPrint";

const brief = {
  id: "brief",
  domain: "physical" as const,
  title: "Neurology visit",
  appointment_date: "2026-08-01",
  date_from: "2026-07-01",
  date_to: "2026-07-31",
  issue_ids: ["pain"],
  include_period_overlap: false,
  include_interventions: false,
  include_excerpts: false,
  excerpt_occurrence_ids: [],
  image_attachment_ids: ["image-1"],
  help_note: null,
  content_text: "Line one\nLine two",
  created_at: "",
  updated_at: "",
};

describe("VisitBriefPrint", () => {
  it("shows patient-reported copy, selected images, and prints", () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    render(
      <VisitBriefPrint
        brief={brief}
        content={brief.content_text}
        onContentChange={vi.fn()}
      />,
    );
    expect(screen.getByText("Patient-reported visit brief")).toBeVisible();
    expect(screen.getByText("Neurology visit")).toBeVisible();
    expect(screen.getByText(/Appointment: 2026-08-01/)).toBeVisible();
    expect(screen.getByLabelText("Brief content")).toHaveValue(
      "Line one\nLine two",
    );
    fireEvent.click(screen.getByRole("button", { name: "Print" }));
    expect(print).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Image" }));
    expect(screen.getByText("Preview")).toBeVisible();
  });
});
