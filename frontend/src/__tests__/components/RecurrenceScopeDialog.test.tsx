import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RecurrenceScopeDialog } from "../../components/RecurrenceScopeDialog";

describe("RecurrenceScopeDialog", () => {
  it("offers all three scopes with a dated description", () => {
    render(
      <RecurrenceScopeDialog
        open
        action="edit"
        occurrenceDate="2026-09-21"
        occurrenceTime="09:00"
        onSelect={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByTestId("scope-option-this")).toHaveTextContent(
      "This slot",
    );
    expect(screen.getByTestId("scope-option-this")).toHaveTextContent(
      "09:00",
    );
    expect(screen.getByTestId("scope-option-following")).toBeInTheDocument();
    expect(screen.getByTestId("scope-option-all")).toBeInTheDocument();
  });

  it("reports the chosen scope", () => {
    const onSelect = vi.fn();
    render(
      <RecurrenceScopeDialog
        open
        action="edit"
        occurrenceDate="2026-09-21"
        occurrenceTime="09:00"
        onSelect={onSelect}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("scope-option-following"));

    expect(onSelect).toHaveBeenCalledWith("following");
  });

  it("frames a deletion as a delete question", () => {
    render(
      <RecurrenceScopeDialog
        open
        action="delete"
        occurrenceDate="2026-09-21"
        occurrenceTime="09:00"
        onSelect={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByText("Delete repeating slot")).toBeInTheDocument();
    expect(screen.getByTestId("scope-option-this")).toHaveTextContent(
      "Delete only",
    );
  });
});
