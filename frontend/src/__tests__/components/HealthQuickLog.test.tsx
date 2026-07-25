import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
vi.mock("../../api/health", () => ({ createHealthOccurrence: vi.fn(), findExactHealthIssue: vi.fn().mockResolvedValue([]) }));
vi.mock("../../api/comments", () => ({ signUpload: vi.fn(), uploadFileToGcs: vi.fn(), finalizeAttachment: vi.fn() }));
import { HealthQuickLog } from "../../components/HealthQuickLog";
describe("HealthQuickLog", () => { it("renders physical prompt and severity endpoints", () => { render(<HealthQuickLog domain="physical" />); expect(screen.getByLabelText("What are you noticing?")).toBeVisible(); expect(screen.getByText("Severity: 5/10")).toBeVisible(); expect(screen.getByRole("button", { name: "Save issue" })).toBeVisible(); }); it("defaults to Other and progressively reveals details", () => { render(<HealthQuickLog domain="mental" />); expect(screen.getByDisplayValue("Other")).toBeVisible(); expect(screen.queryByLabelText("Notes")).toBeNull(); fireEvent.click(screen.getByText("More details")); expect(screen.getByLabelText("Notes")).toBeVisible(); }); });
