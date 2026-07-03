import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createSessionFeedback } from "../../api/sessionFeedback";
import { SessionFeedbackForm } from "../../components/SessionFeedbackForm";

vi.mock("../../api/sessionFeedback", () => ({
  createSessionFeedback: vi.fn(async () => ({
    id: "f1",
    time_block_id: "b1",
    focus_rating: 4,
    work_rating: 5,
    note: "flowed",
    learning_id: null,
  })),
}));

describe("SessionFeedbackForm", () => {
  it("submits focus + work ratings and optional note", async () => {
    const onSaved = vi.fn();

    render(<SessionFeedbackForm blockId="b1" onSaved={onSaved} />);

    fireEvent.click(screen.getByLabelText(/focus quality 4/i));
    fireEvent.click(screen.getByLabelText(/work done 5/i));
    fireEvent.change(screen.getByPlaceholderText(/what could/i), {
      target: { value: "flowed" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(createSessionFeedback).toHaveBeenCalledWith("b1", {
      focus_rating: 4,
      work_rating: 5,
      note: "flowed",
    });
  });

  it("disables save until both ratings are picked", () => {
    render(<SessionFeedbackForm blockId="b1" />);

    expect(screen.getByRole("button", { name: /save/i })).toBeDisabled();
  });
});
