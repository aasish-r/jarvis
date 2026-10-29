import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CommentComposer } from "../../components/CommentComposer";

const { createCommentMock } = vi.hoisted(() => ({
  createCommentMock: vi.fn(),
}));

vi.mock("../../api/comments", async () => {
  return {
    createComment: createCommentMock,
    signUpload: vi.fn(async () => ({
      attachment_id: "a1",
      upload_url: "https://fake/upload",
      gcs_object: "x",
      expires_at: new Date().toISOString(),
    })),
    uploadFileToGcs: vi.fn(async () => undefined),
    finalizeAttachment: vi.fn(async () => undefined),
  };
});

import { signUpload } from "../../api/comments";

describe("CommentComposer", () => {
  beforeEach(() => {
    createCommentMock.mockReset();
    createCommentMock.mockResolvedValue({ id: "c1" });
  });

  it("posts a text-only comment against a task parent", async () => {
    const onPosted = vi.fn();
    render(<CommentComposer parent={{ taskId: "t1" }} onPosted={onPosted} />);
    fireEvent.change(screen.getByPlaceholderText(/add a comment/i), {
      target: { value: "hi" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() => expect(onPosted).toHaveBeenCalled());
    expect(createCommentMock).toHaveBeenCalledWith({ taskId: "t1" }, "hi", []);
  });

  it("posts against a note parent", async () => {
    const onPosted = vi.fn();
    render(<CommentComposer parent={{ noteId: "n1" }} onPosted={onPosted} />);
    fireEvent.change(screen.getByPlaceholderText(/add a comment/i), {
      target: { value: "note thought" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() => expect(onPosted).toHaveBeenCalled());
    expect(createCommentMock).toHaveBeenCalledWith(
      { noteId: "n1" },
      "note thought",
      [],
    );
  });

  it("uploads a photo and posts its attachment id", async () => {
    const onPosted = vi.fn();
    render(<CommentComposer parent={{ noteId: "n1" }} onPosted={onPosted} />);
    const file = new File(["x"], "x.jpg", { type: "image/jpeg" });
    const input = screen.getByTestId("file-input");
    fireEvent.change(input, { target: { files: [file] } });

    // The attachment is finalized before Send becomes available again.
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^send$/i })).toBeEnabled(),
    );
    expect(signUpload).toHaveBeenCalledWith("x.jpg", "image/jpeg", 1);

    fireEvent.click(screen.getByRole("button", { name: /^send$/i }));
    await waitFor(() => expect(onPosted).toHaveBeenCalled());
    expect(createCommentMock).toHaveBeenCalledWith({ noteId: "n1" }, null, [
      "a1",
    ]);
  });

  it("disables send while an upload is in flight", async () => {
    render(<CommentComposer parent={{ noteId: "n1" }} onPosted={() => {}} />);
    const file = new File(["x"], "x.jpg", { type: "image/jpeg" });
    const input = screen.getByTestId("file-input");
    fireEvent.change(input, { target: { files: [file] } });
    expect(screen.getByRole("button", { name: /^send$/i })).toBeDisabled();
  });
});
