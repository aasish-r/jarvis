import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { CommentThread } from "../../components/CommentThread";

vi.mock("../../api/comments", () => ({
  listComments: vi.fn(async () => []),
}));

describe("CommentThread", () => {
  it("shows empty state", async () => {
    render(<CommentThread taskId="t1" />);
    await waitFor(() =>
      expect(screen.getByText(/no comments yet/i)).toBeInTheDocument(),
    );
  });
});
