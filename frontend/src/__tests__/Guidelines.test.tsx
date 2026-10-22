import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Guidelines } from "../pages/Guidelines";
import { GuidelineCard } from "../components/GuidelineCard";
import { GuidelineModal } from "../components/GuidelineModal";
import type { Guideline } from "../types/guidelines";

vi.mock("../hooks/useGuidelines", () => ({
  useGuidelines: () => ({
    guidelines: [
      {
        id: "g-1",
        user_id: "u-1",
        kind: "generic",
        text: "Sleep by 12:00 AM",
        is_hard: true,
        dow_mask: "MTWTFSS",
        status: "active",
        params: { kind: "generic", text: "Sleep by 12:00 AM" },
        created_at: "2026-05-22T00:00:00Z",
        updated_at: "2026-05-22T00:00:00Z",
      },
    ],
    loading: false,
    isError: false,
    refetch: vi.fn(),
    create: vi.fn(),
    update: vi.fn(),
    archive: vi.fn(),
  }),
}));

describe("GuidelineModal", () => {
  beforeEach(() => {
    vi.spyOn(window, "confirm").mockImplementation(() => true);
  });

  it("requires guideline text", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <GuidelineModal
        open={true}
        mode="create"
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Add guideline/i }));

    expect(
      await screen.findByText(/write the guideline text/i),
    ).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();
  });

  it("submits text-first guideline payload", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <GuidelineModal
        open={true}
        mode="create"
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    fireEvent.change(screen.getByLabelText(/Guideline text/i), {
      target: { value: "Sleep by 12:00 AM" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add guideline/i }));

    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(onSave).toHaveBeenCalledWith({
      text: "Sleep by 12:00 AM",
      is_hard: false,
      dow_mask: "MTWTFSS",
    });
  });
});

describe("GuidelineCard", () => {
  beforeEach(() => {
    vi.spyOn(window, "confirm").mockImplementation(() => true);
  });

  it("renders the guideline text first", () => {
    const guideline: Guideline = {
      id: "g-1",
      user_id: "u-1",
      kind: "generic",
      text: "Sleep by 12:00 AM",
      is_hard: true,
      dow_mask: "MTWTFSS",
      status: "active",
      params: { kind: "generic", text: "Sleep by 12:00 AM" },
      created_at: "2026-05-22T00:00:00Z",
      updated_at: "2026-05-22T00:00:00Z",
    } as const;

    render(
      <GuidelineCard
        guideline={guideline}
        onEdit={vi.fn()}
        onTogglePill={vi.fn()}
        onArchive={vi.fn()}
      />,
    );

    expect(screen.getByText("Sleep by 12:00 AM")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Strictness:/i }),
    ).toHaveTextContent("hard");
  });
});

describe("Guidelines page", () => {
  it("shows the text-first composer and no kind filters", () => {
    render(<Guidelines />);

    expect(screen.getByPlaceholderText(/Add a guideline/i)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /\+ Add guideline/i }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Time budget/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Rule/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Custom guideline/i }),
    ).not.toBeInTheDocument();
  });

  it("composes the shared guidelines.list View Component", () => {
    render(<Guidelines />);

    expect(screen.getByTestId("guidelines-list-view")).toHaveTextContent(
      "Sleep by 12:00 AM",
    );
  });
});
