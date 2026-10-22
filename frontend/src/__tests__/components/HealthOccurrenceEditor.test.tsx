import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { patchHealthOccurrenceMock, useHealthProfileMock } = vi.hoisted(() => ({
  patchHealthOccurrenceMock: vi.fn(),
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../api/health", () => ({
  createHealthApi: (profileUserId?: string) => ({
    profileUserId,
    patchHealthOccurrence: (id: string, patch: unknown) =>
      profileUserId
        ? patchHealthOccurrenceMock(id, patch, profileUserId)
        : patchHealthOccurrenceMock(id, patch),
    deleteHealthOccurrence: vi.fn(),
    errorMessage: (error: { response?: { status?: number } }) =>
      profileUserId && error?.response?.status === 404
        ? "Access changed. Choose another profile."
        : "Couldn’t save",
  }),
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));
import { HealthOccurrenceEditor } from "../../components/HealthOccurrenceEditor";

const occurrence = {
  id: "occurrence",
  issue_id: "issue",
  start_date: "2026-09-01",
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
  source_type: "direct" as const,
  source_journal_id: null,
  source_suggestion_id: null,
  source_excerpt: null,
  attachments: [],
  created_at: "",
  updated_at: "",
};

describe("HealthOccurrenceEditor", () => {
  it("shows access changed and preserves a shared draft after a 404", async () => {
    useHealthProfileMock.mockReturnValue({
      profile: { user_id: "owner-2" },
      role: "manager",
      canManageRecords: true,
    });
    patchHealthOccurrenceMock.mockRejectedValue({ response: { status: 404 } });
    render(
      <HealthOccurrenceEditor occurrence={occurrence} onChanged={vi.fn()} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit occurrence" }));
    fireEvent.change(screen.getByLabelText("Occurrence notes"), {
      target: { value: "Keep this draft" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Access changed. Choose another profile.",
    );
    expect(screen.getByLabelText("Occurrence notes")).toHaveValue(
      "Keep this draft",
    );
  });
});
