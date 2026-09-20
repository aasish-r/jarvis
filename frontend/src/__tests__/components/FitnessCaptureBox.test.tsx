import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FitnessCaptureBox } from "../../components/FitnessCaptureBox";

describe("FitnessCaptureBox", () => {
  it("submits non-empty text and clears", () => {
    const onSubmit = vi.fn();
    render(<FitnessCaptureBox onSubmit={onSubmit} isLoading={false} />);
    const ta = screen.getByPlaceholderText(/log a meal, weight, workout/i);
    fireEvent.change(ta, { target: { value: "200g paneer" } });
    fireEvent.click(screen.getByRole("button", { name: /capture/i }));
    expect(onSubmit).toHaveBeenCalledWith("200g paneer");
  });

  it("disables submit when empty", () => {
    render(<FitnessCaptureBox onSubmit={vi.fn()} isLoading={false} />);
    expect(screen.getByRole("button", { name: /capture/i })).toBeDisabled();
  });

  it("disables submit while loading", () => {
    render(<FitnessCaptureBox onSubmit={vi.fn()} isLoading={true} />);
    expect(screen.getByRole("button", { name: /capture/i })).toBeDisabled();
  });

  it("shows where the entry will save when a date label is given", () => {
    render(
      <FitnessCaptureBox
        onSubmit={vi.fn()}
        isLoading={false}
        dateLabel="Sun, Sep 20"
      />,
    );
    expect(screen.getByText(/saving to/i)).toBeInTheDocument();
    expect(screen.getByText("Sun, Sep 20")).toBeInTheDocument();
  });

  it("omits the save-to label when no date is given", () => {
    render(<FitnessCaptureBox onSubmit={vi.fn()} isLoading={false} />);
    expect(screen.queryByText(/saving to/i)).not.toBeInTheDocument();
  });
});
