import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  createFocusCheckin,
  createSessionFeedback,
  markSessionDone,
  markSessionMissed,
} from "../../api/sessionFeedback";
import { SessionFeedbackForm } from "../../components/SessionFeedbackForm";

vi.mock("../../api/sessionFeedback", () => ({
  createSessionFeedback: vi.fn(async () => ({
    id: "f1",
    time_block_id: "b1",
    focus_rating: 4,
    work_rating: 5,
    note: "flowed",
    missed_reason: null,
    learning_id: null,
  })),
  createFocusCheckin: vi.fn(async () => ({
    id: "f1",
    time_block_id: "b1",
    focus_rating: null,
    work_rating: null,
    note: null,
    missed_reason: null,
    learning_id: null,
  })),
  markSessionDone: vi.fn(async () => ({
    id: "b1",
  })),
  markSessionMissed: vi.fn(async () => ({
    id: "b1",
  })),
}));

describe("SessionFeedbackForm", () => {
  beforeEach(() => vi.clearAllMocks());

  it("submits focus + work ratings and optional note", async () => {
    const onSaved = vi.fn();

    render(<SessionFeedbackForm blockId="b1" onSaved={onSaved} />);

    fireEvent.click(screen.getByRole("button", { name: /^done$/i }));
    fireEvent.click(screen.getByLabelText(/focus quality 4/i));
    fireEvent.click(screen.getByLabelText(/work done 5/i));
    fireEvent.change(screen.getByPlaceholderText(/optional note/i), {
      target: { value: "flowed" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(markSessionDone).toHaveBeenCalledWith("b1");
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

  it("saves a missed reason and note", async () => {
    const onSaved = vi.fn();

    render(<SessionFeedbackForm blockId="b1" onSaved={onSaved} />);

    fireEvent.click(screen.getByRole("button", { name: /^missed$/i }));
    fireEvent.click(screen.getByRole("button", { name: /interrupted/i }));
    fireEvent.change(screen.getByPlaceholderText(/what happened/i), {
      target: { value: "A call came in." },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(markSessionMissed).toHaveBeenCalledWith("b1");
    expect(createSessionFeedback).toHaveBeenCalledWith("b1", {
      missed_reason: "interrupted",
      note: "A call came in.",
    });
  });

  it("saves blank focus check-in feedback without an outcome", async () => {
    const onSaved = vi.fn();

    render(
      <SessionFeedbackForm
        blockId="b1"
        mode="focus_checkin"
        onSaved={onSaved}
      />,
    );

    expect(
      screen.queryByRole("button", { name: /^done$/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^missed$/i }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /save/i })).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(createFocusCheckin).toHaveBeenCalledWith("b1", {
      focus_rating: null,
      work_rating: null,
      note: null,
    });
  });
});
