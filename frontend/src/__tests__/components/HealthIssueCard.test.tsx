import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
vi.mock("../../api/health", () => ({ getHealthIssue: vi.fn() }));
import { HealthIssueCard } from "../../components/HealthIssueCard";
describe("HealthIssueCard", () => { it("shows factual summary values", () => { render(<HealthIssueCard issue={{ id: "1", domain: "physical", display_name: "Pain", normalized_name: "pain", primary_category: "Pain", merged_into_id: null, created_at: "", updated_at: "", first_reported_date: "2026-01-01", latest_reported_date: "2026-01-02", reported_day_count: 2, observed_runs: [["2026-01-01", "2026-01-02"]], period_overlap: null }} />); expect(screen.getByText(/2 unique days/)).toBeVisible(); expect(screen.getByText(/Observed/)).toBeVisible(); }); });
