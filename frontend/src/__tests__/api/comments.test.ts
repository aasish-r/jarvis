import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/client", () => ({
  default: {
    get: vi.fn(async () => ({ data: [] })),
    post: vi.fn(async () => ({ data: { id: "c1" } })),
  },
}));

import api from "../../api/client";
import { createComment, listComments } from "../../api/comments";

describe("comments API parent paths", () => {
  it("lists a task's comments under the task collection", async () => {
    await listComments({ taskId: "t1" });
    expect(api.get).toHaveBeenCalledWith("/tasks/t1/comments");
  });

  it("lists a note's comments under the comments-owned note collection", async () => {
    await listComments({ noteId: "n1" });
    expect(api.get).toHaveBeenCalledWith("/comments/notes/n1/comments");
  });

  it("creates a task comment with the shared body and attachment payload", async () => {
    await createComment({ taskId: "t1" }, "hi", ["a1"]);
    expect(api.post).toHaveBeenCalledWith("/tasks/t1/comments", {
      body: "hi",
      attachment_ids: ["a1"],
    });
  });

  it("creates a note comment with the shared body and attachment payload", async () => {
    await createComment({ noteId: "n1" }, null, ["a1"]);
    expect(api.post).toHaveBeenCalledWith("/comments/notes/n1/comments", {
      body: null,
      attachment_ids: ["a1"],
    });
  });
});
