import { useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { listHealthIssuesMock, getHealthIssueMock } = vi.hoisted(() => ({
  listHealthIssuesMock: vi.fn(),
  getHealthIssueMock: vi.fn(),
}));
vi.mock("../../hooks/useHealthApi", () => {
  const api = {
    listHealthIssues: listHealthIssuesMock,
    getHealthIssue: getHealthIssueMock,
    profileUserId: "owner-2",
  };
  return { useHealthApi: () => api };
});

import { useHealthIssues } from "../../hooks/useHealthIssues";

function RefreshIssues() {
  const { refetch } = useHealthIssues("physical", { status: "open" }, true);
  return (
    <button type="button" onClick={() => void refetch()}>
      Refresh issues
    </button>
  );
}

function IssueDetailEffect({
  tick,
  onEffect,
}: {
  tick: number;
  onEffect: () => void;
}) {
  const { getIssue } = useHealthIssues("physical", {}, true);
  useEffect(onEffect, [getIssue, onEffect]);
  return <p>{tick}</p>;
}

describe("useHealthIssues", () => {
  it("refetches the selected profile's filtered issue query", async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    listHealthIssuesMock.mockResolvedValue([]);
    render(
      <QueryClientProvider client={client}>
        <RefreshIssues />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(listHealthIssuesMock).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: "Refresh issues" }));

    await waitFor(() => expect(listHealthIssuesMock).toHaveBeenCalledTimes(2));
  });

  it("keeps the issue detail callback stable when its parent rerenders", () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const onEffect = vi.fn();
    const view = render(
      <QueryClientProvider client={client}>
        <IssueDetailEffect tick={0} onEffect={onEffect} />
      </QueryClientProvider>,
    );

    expect(onEffect).toHaveBeenCalledOnce();
    view.rerender(
      <QueryClientProvider client={client}>
        <IssueDetailEffect tick={1} onEffect={onEffect} />
      </QueryClientProvider>,
    );

    expect(onEffect).toHaveBeenCalledOnce();
  });
});
