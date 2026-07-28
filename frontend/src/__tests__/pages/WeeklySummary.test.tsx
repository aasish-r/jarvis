import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { WeeklySummary } from "../../pages/WeeklySummary";
import type { WeeklySummary as WeeklySummaryData } from "../../types/api";

const summary = {
  id: "summary-1",
  week_start: "2026-07-20",
  narrative: "A steady week.",
  patterns: [{ observation: "Late nights three times", domain: "sleep" }],
  wins: ["Kept moving"],
  promises: [],
  reflection_question: "What would help?",
  push_level_used: 3,
  generated_at: "2026-07-27T00:00:00Z",
} as unknown as WeeklySummaryData;

vi.mock("../../api/weekly-summary", () => ({
  getLatest: vi.fn(async () => summary),
}));

describe("WeeklySummary", () => {
  it("renders pattern observations returned by the API", async () => {
    render(<WeeklySummary />);

    expect(await screen.findByText("Late nights three times")).toBeInTheDocument();
  });
});
