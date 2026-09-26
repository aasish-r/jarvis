import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/tasks", () => ({
  listBoardTasks: vi.fn(async () => ({
    data: {
      pending_review: [],
      confirmed: [{ id: "task-1", title: "Refactor board" }],
      scheduled: [],
      in_progress: [],
      done: [],
      skipped: [],
    },
    total: null,
  })),
}));

import { listBoardTasks } from "../../api/tasks";
import { useBoardTasks } from "../../hooks/useBoardTasks";
import { queryKeys } from "../../lib/queryKeys";

function makeWrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
  };
}

function makeClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

describe("useBoardTasks", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("loads the board from the board query key", async () => {
    const client = makeClient();
    const { result } = renderHook(() => useBoardTasks(), {
      wrapper: makeWrapper(client),
    });

    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.board.confirmed).toHaveLength(1);
    expect(client.getQueryData(queryKeys.tasks.board())).toBeDefined();
  });

  it("refetches when a tasks effect invalidates the board key", async () => {
    const client = makeClient();
    const { result } = renderHook(() => useBoardTasks(), {
      wrapper: makeWrapper(client),
    });

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(listBoardTasks).toHaveBeenCalledTimes(1);

    await client.invalidateQueries({ queryKey: queryKeys.tasks.board() });

    await waitFor(() => expect(listBoardTasks).toHaveBeenCalledTimes(2));
  });
});
