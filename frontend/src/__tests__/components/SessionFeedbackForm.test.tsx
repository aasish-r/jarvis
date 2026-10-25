import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  createFocusCheckin,
  createSessionFeedback,
  markSessionDone,
} from "../../api/sessionFeedback";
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
  createFocusCheckin: vi.fn(async () => ({
    id: "f1",
    time_block_id: "b1",
    focus_rating: null,
    work_rating: null,
    note: null,
    learning_id: null,
  })),
  markSessionDone: vi.fn(async () => ({
    id: "b1",
  })),
}));

describe("SessionFeedbackForm", () => {
  beforeEach(() => vi.clearAllMocks());

  it("submits focus + work ratings and optional note", async () => {
    const onSaved = vi.fn();

    render(<SessionFeedbackForm blockId="b1" onSaved={onSaved} />);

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

  it("has no missed outcome: the resolution form only marks done", () => {
    render(<SessionFeedbackForm blockId="b1" />);

    expect(
      screen.queryByRole("button", { name: /^done$/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^missed$/i }),
    ).not.toBeInTheDocument();
  });

  it("hands a done resolution to the trust spine without writing directly", async () => {
    const onSubmit = vi.fn(async () => {});

    render(<SessionFeedbackForm blockId="b1" onSubmit={onSubmit} />);

    fireEvent.click(screen.getByLabelText(/focus quality 4/i));
    fireEvent.click(screen.getByLabelText(/work done 5/i));
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        outcome: "done",
        focus_rating: 4,
        work_rating: 5,
        note: null,
      }),
    );
    expect(markSessionDone).not.toHaveBeenCalled();
    expect(createSessionFeedback).not.toHaveBeenCalled();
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

    expect(screen.getByRole("button", { name: /save/i })).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(createFocusCheckin).toHaveBeenCalledWith("b1", {
      focus_rating: null,
      work_rating: null,
      note: null,
    });
  });

  it("lets the focus check-in be skipped without any write", () => {
    const onClose = vi.fn();

    render(
      <SessionFeedbackForm
        blockId="b1"
        mode="focus_checkin"
        onClose={onClose}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /skip/i }));

    expect(onClose).toHaveBeenCalled();
    expect(createFocusCheckin).not.toHaveBeenCalled();
  });

  it("lists the block's tasks read-only above the ratings", () => {
    render(
      <SessionFeedbackForm
        blockId="b1"
        mode="focus_checkin"
        tasks={[
          { id: "t1", title: "Write intro" },
          { id: "t2", title: "Review the PR" },
        ]}
      />,
    );

    const list = screen.getByTestId("session-tasks");
    expect(list).toHaveTextContent("Write intro");
    expect(list).toHaveTextContent("Review the PR");
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);

    const ratings = screen.getByText("Focus quality");
    expect(
      list.compareDocumentPosition(ratings) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("renders the unchanged form when the block has no tasks", () => {
    render(<SessionFeedbackForm blockId="b1" mode="focus_checkin" />);

    expect(screen.queryByTestId("session-tasks")).not.toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(11);
  });
});
