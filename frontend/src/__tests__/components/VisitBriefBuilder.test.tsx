import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { VisitBriefBuilder } from "../../components/VisitBriefBuilder";

const issue = {
  id: "pain",
  domain: "physical" as const,
  display_name: "Migraine",
  normalized_name: "migraine",
  primary_category: "Pain",
  merged_into_id: null,
  created_at: "",
  updated_at: "",
  first_reported_date: null,
  latest_reported_date: null,
  reported_day_count: 0,
  observed_runs: [],
  period_overlap: null,
};
const detail = {
  ...issue,
  occurrences: [
    {
      id: "occ-1",
      issue_id: "pain",
      start_date: "2026-07-01",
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
      source_type: "journal" as const,
      source_journal_id: null,
      source_suggestion_id: null,
      source_excerpt: "Light hurt",
      attachments: [
        {
          id: "link-1",
          attachment_id: "image-1",
          caption: "eye",
          body_area_note: null,
          created_at: "",
        },
      ],
      created_at: "",
      updated_at: "",
    },
  ],
};

describe("VisitBriefBuilder", () => {
  it("does not offer journal excerpts for a shared brief", async () => {
    render(
      <VisitBriefBuilder
        domain="physical"
        issues={[issue]}
        getIssue={vi.fn().mockResolvedValue(detail)}
        onSubmit={() => {}}
        allowExcerpts={false}
      />,
    );

    fireEvent.click(screen.getByRole("checkbox", { name: "Migraine" }));

    expect(await screen.findByText("Brief details")).toBeVisible();
    expect(
      screen.queryByRole("checkbox", { name: "Include excerpts" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Include excerpt: Light hurt"),
    ).not.toBeInTheDocument();
  });

  it("collects only explicitly selected same-domain excerpts and images", async () => {
    const onSubmit = vi.fn();
    render(
      <VisitBriefBuilder
        domain="physical"
        issues={[issue]}
        getIssue={vi.fn().mockResolvedValue(detail)}
        onSubmit={onSubmit}
      />,
    );

    expect(screen.getByLabelText("Appointment date")).toHaveAttribute(
      "type",
      "date",
    );
    expect(screen.getByLabelText("From")).toHaveAttribute("type", "date");
    expect(
      screen.getByRole("checkbox", { name: "Include cycle timing" }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Include interventions" }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Include excerpts" }),
    ).toBeChecked();
    fireEvent.change(screen.getByLabelText("Brief title"), {
      target: { value: "Neurology visit" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "Migraine" }));
    fireEvent.click(
      await screen.findByRole("checkbox", {
        name: /Include excerpt: Light hurt/,
      }),
    );
    fireEvent.click(
      screen.getByRole("checkbox", { name: /Include image: eye/ }),
    );
    fireEvent.change(screen.getByLabelText("Help note"), {
      target: { value: "Find patterns" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create brief" }));

    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        domain: "physical",
        title: "Neurology visit",
        issue_ids: ["pain"],
        include_period_overlap: true,
        include_interventions: true,
        include_excerpts: true,
        excerpt_occurrence_ids: ["occ-1"],
        image_attachment_ids: ["image-1"],
        help_note: "Find patterns",
      }),
    );
  });
});
