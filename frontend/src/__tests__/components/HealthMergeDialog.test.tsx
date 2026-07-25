import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
vi.mock("../../api/health", () => ({ listMergeCandidates: vi.fn().mockResolvedValue([]), mergeHealthIssue: vi.fn(), reverseHealthIssueMerge: vi.fn() }));
import { HealthMergeDialog } from "../../components/HealthMergeDialog";
describe("HealthMergeDialog", () => { it("explains preservation", () => { render(<HealthMergeDialog issue={{ id: "1", domain: "mental", display_name: "Stress", normalized_name: "stress", primary_category: "Mood and emotions", merged_into_id: null, created_at: "", updated_at: "", first_reported_date: null, latest_reported_date: null, reported_day_count: 0, observed_runs: [], period_overlap: null }} onClose={() => {}} onChanged={() => {}} />); expect(screen.getByText(/occurrences remain preserved/)).toBeVisible(); }); });
