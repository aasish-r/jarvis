import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CommentComposer } from "../../components/CommentComposer";

vi.mock("../../api/comments", async () => {
  return {
    signUpload: vi.fn(async () => ({
      attachment_id: "a1",
      upload_url: "https://fake/upload",
      gcs_object: "x",
      expires_at: new Date().toISOString(),
    })),
    uploadFileToGcs: vi.fn(async () => undefined),
    finalizeAttachment: vi.fn(async () => undefined),
    createComment: vi.fn(async () => ({ id: "c1" })),
  };
});

describe("CommentComposer", () => {
  it("posts text-only comment", async () => {
    const onPosted = vi.fn();
    render(<CommentComposer taskId="t1" onPosted={onPosted} />);
    fireEvent.change(screen.getByPlaceholderText(/add a comment/i), {
      target: { value: "hi" },
    });
    fireEvent.click(screen.getByText(/send/i));
    await waitFor(() => expect(onPosted).toHaveBeenCalled());
  });

  it("disables send while uploads in flight", async () => {
    render(<CommentComposer taskId="t1" onPosted={() => {}} />);
    const file = new File(["x"], "x.jpg", { type: "image/jpeg" });
    const input = screen.getByTestId("file-input") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });
    // Send disabled until upload finishes; we can't easily await the queue here
    expect(screen.getByText(/send/i)).toBeDisabled();
  });
});
