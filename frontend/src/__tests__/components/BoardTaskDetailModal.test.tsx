import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BoardTaskDetailModal } from "../../components/BoardTaskDetailModal";
import type { TaskResponse } from "../../types/tasks";

const api = vi.hoisted(() => ({ getTask: vi.fn() }));

vi.mock("../../api/tasks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/tasks")>();
  return { ...actual, getTask: api.getTask };
});

// The detail editor is covered by its own suite; this proves the board hands it
// the full task it fetched and forwards the editor's write notice.
vi.mock("../../components/TaskDetailModal", () => ({
  TaskDetailModal: ({
    task,
    onUpdate,
  }: {
    task: { title: string };
    onUpdate: () => void;
  }) => (
    <div role="dialog" aria-label="Task details">
      Task: {task.title}
      <button onClick={onUpdate}>write task</button>
    </div>
  ),
}));

function task(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    title: "Write the spec",
    reference_number: 1043,
    ...overrides,
  } as TaskResponse;
}

function renderModal(
  taskId = "task-1",
  onClose = vi.fn(),
  onChanged?: () => void,
) {
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <BoardTaskDetailModal
        taskId={taskId}
        onClose={onClose}
        onChanged={onChanged}
      />
    </QueryClientProvider>,
  );
  return onClose;
}

describe("BoardTaskDetailModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows a quiet loading state while the task read is in flight", () => {
    api.getTask.mockReturnValue(new Promise<TaskResponse>(() => {}));

    renderModal();

    expect(screen.getByText("Opening task…")).toBeInTheDocument();
  });

  it("hands the fetched task to the one detail editor", async () => {
    api.getTask.mockResolvedValue(task());

    renderModal();

    expect(await screen.findByText("Task: Write the spec")).toBeInTheDocument();
    expect(api.getTask).toHaveBeenCalledWith("task-1");
  });

  it("forwards the editor's write notice without closing it", async () => {
    api.getTask.mockResolvedValue(task());
    const onChanged = vi.fn();
    const onClose = renderModal("task-1", vi.fn(), onChanged);

    await screen.findByText("Task: Write the spec");
    fireEvent.click(screen.getByRole("button", { name: "write task" }));

    // A write that leaves the editor open still tells the board the card moved.
    expect(onChanged).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByText("Task: Write the spec")).toBeInTheDocument();
  });

  it("reports a task that can no longer be opened", async () => {
    api.getTask.mockRejectedValue(new Error("404"));
    const onClose = renderModal("gone");

    expect(
      await screen.findByText("Couldn't open this task"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByText("Close"));
    expect(onClose).toHaveBeenCalled();
  });
});
