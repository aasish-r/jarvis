import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
vi.mock("../../hooks/useHealthIssues", () => ({ useHealthIssues: () => ({ issues: [], loading: false, refresh: vi.fn() }) }));
vi.mock("../../api/health", () => ({ createHealthOccurrence: vi.fn(), findExactHealthIssue: vi.fn().mockResolvedValue([]) })); vi.mock("../../api/comments", () => ({}));
import { HealthIssuesTab } from "../../components/HealthIssuesTab";
describe("HealthIssuesTab", () => { it("links the domain-specific visit brief", () => { render(<HealthIssuesTab domain="physical" />); expect(screen.getByRole("link", { name: "Prepare visit brief" })).toHaveAttribute("href", "/health/visit-brief?domain=physical"); }); });
