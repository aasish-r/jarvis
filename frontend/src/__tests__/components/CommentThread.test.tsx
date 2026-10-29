import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { CommentThread } from "../../components/CommentThread";
import type { Comment } from "../../types/comments";

const { listCommentsMock } = vi.hoisted(() => ({
  listCommentsMock: vi.fn(),
}));

vi.mock("../../api/comments", () => ({
  listComments: listCommentsMock,
  // The composer is always rendered below the thread; it only needs the
  // attachment helpers to exist.
  createComment: vi.fn(),
  signUpload: vi.fn(),
  uploadFileToGcs: vi.fn(),
  finalizeAttachment: vi.fn(),
}));

function makeComment(overrides: Partial<Comment> = {}): Comment {
  return {
    id: "c1",
    task_id: "t1",
    body: "First thought.",
    source: "web",
    ai_confidence: null,
    created_at: "2026-09-01T00:00:00Z",
    updated_at: "2026-09-01T00:00:00Z",
    attachments: [],
    ...overrides,
  };
}

describe("CommentThread", () => {
  it("shows the task empty state for a task parent", async () => {
    listCommentsMock.mockResolvedValue([]);
    render(<CommentThread parent={{ taskId: "t1" }} />);
    await waitFor(() =>
      expect(
        screen.getByText(/no comments yet.*about this task/i),
      ).toBeInTheDocument(),
    );
  });

  it("talks to the task comments endpoint for a task parent", async () => {
    listCommentsMock.mockResolvedValue([]);
    render(<CommentThread parent={{ taskId: "t1" }} />);
    await waitFor(() =>
      expect(listCommentsMock).toHaveBeenLastCalledWith({ taskId: "t1" }),
    );
  });

  it("talks to the note comments endpoint for a note parent", async () => {
    listCommentsMock.mockResolvedValue([]);
    render(<CommentThread parent={{ noteId: "n1" }} />);
    await waitFor(() =>
      expect(listCommentsMock).toHaveBeenLastCalledWith({ noteId: "n1" }),
    );
    expect(
      await screen.findByText(/no comments yet.*about this note/i),
    ).toBeInTheDocument();
  });

  it("reloads when the parent switches from a task to a note", async () => {
    listCommentsMock.mockResolvedValue([]);
    const { rerender } = render(<CommentThread parent={{ taskId: "t1" }} />);
    await waitFor(() =>
      expect(listCommentsMock).toHaveBeenLastCalledWith({ taskId: "t1" }),
    );

    rerender(<CommentThread parent={{ noteId: "n1" }} />);

    await waitFor(() =>
      expect(listCommentsMock).toHaveBeenLastCalledWith({ noteId: "n1" }),
    );
  });

  it("renders the thread and the composer for a note", async () => {
    listCommentsMock.mockResolvedValueOnce([makeComment()]);
    render(<CommentThread parent={{ noteId: "n1" }} />);

    expect(await screen.findByText("First thought.")).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/add a comment/i)).toBeInTheDocument();
  });
});
