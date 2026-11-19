import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/goals", () => ({
  listGoalProgress: vi.fn(),
}));

import { listGoalProgress } from "../../api/goals";
import { GoalDetailModal } from "../../components/GoalDetailModal";
import { queryClient as appQueryClient } from "../../lib/queryClient";
import type { GoalProgressResponse } from "../../types/goals";
import {
  GoalListView,
  type GoalListViewItem,
} from "../../viewComponents/GoalListView";

const goal: GoalListViewItem = {
  id: "g1",
  name: "Run a marathon",
  status: "active",
};

function note(
  id: string,
  date: string,
  text: string,
  sentiment: number,
  created = `${date}T08:00:00Z`,
): GoalProgressResponse {
  return {
    id,
    goal_id: "g1",
    note: text,
    sentiment,
    status: "active",
    date,
    created_at: created,
  };
}

function makeClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
}

function renderModal(client = makeClient()) {
  render(
    <QueryClientProvider client={client}>
      <GoalDetailModal goal={goal} onClose={vi.fn()} />
    </QueryClientProvider>,
  );
  return client;
}

beforeEach(() => {
  vi.mocked(listGoalProgress).mockReset();
});

describe("GoalDetailModal progress notes", () => {
  it("lists notes newest first with a named mood", async () => {
    vi.mocked(listGoalProgress).mockResolvedValue([
      note("a", "2026-11-10", "Easy 5k", 4),
      note("b", "2026-11-17", "Hurt my knee", 2),
      note("c", "2026-11-17", "Evening stretch", 3, "2026-11-17T20:00:00Z"),
    ]);
    renderModal();

    await screen.findByText("Hurt my knee");
    const items = within(screen.getByRole("dialog")).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      expect.stringContaining("Evening stretch"),
      expect.stringContaining("Hurt my knee"),
      expect.stringContaining("Easy 5k"),
    ]);
    expect(
      within(items[1]).getByRole("img", { name: "Mood 2 of 5" }),
    ).toBeInTheDocument();
    expect(within(items[1]).getByText("Nov 17")).toBeInTheDocument();
  });

  it("says so when there is no progress", async () => {
    vi.mocked(listGoalProgress).mockResolvedValue([]);
    renderModal();
    expect(
      await screen.findByText(
        "No progress yet. Write about this goal in your journal and it will show up here.",
      ),
    ).toBeInTheDocument();
  });

  it("shows the goal on a failed load and retries", async () => {
    vi.mocked(listGoalProgress)
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce([note("a", "2026-11-10", "Back on track", 5)]);
    renderModal();

    expect(await screen.findByText("Couldn't load progress.")).toBeVisible();
    expect(
      screen.getByRole("dialog", { name: /Run a marathon/ }),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Back on track")).toBeInTheDocument();
    expect(listGoalProgress).toHaveBeenCalledTimes(2);
  });

  it("S8/AC7: a note written outside this browser shows when the dialog reopens", async () => {
    // One shared client with the app's own defaults (30 s staleTime), as on
    // the page: closing the dialog keeps its cached list around.
    const client = new QueryClient({
      defaultOptions: {
        queries: {
          ...appQueryClient.getDefaultOptions().queries,
          retry: false,
        },
      },
    });
    const empty =
      "No progress yet. Write about this goal in your journal and it will show up here.";

    vi.mocked(listGoalProgress).mockResolvedValue([]);
    const first = render(
      <QueryClientProvider client={client}>
        <GoalDetailModal goal={goal} onClose={vi.fn()} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText(empty)).toBeInTheDocument();
    first.unmount();

    // Another writer (the API, a journal entry) adds a note; no Effects arrive.
    vi.mocked(listGoalProgress).mockResolvedValue([
      note("a", "2026-11-19", "Written elsewhere", 4),
    ]);
    render(
      <QueryClientProvider client={client}>
        <GoalDetailModal goal={goal} onClose={vi.fn()} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Written elsewhere")).toBeInTheDocument();
    expect(screen.queryByText(empty)).toBeNull();
  });

  it("refreshes when the progress family is invalidated", async () => {
    vi.mocked(listGoalProgress).mockResolvedValueOnce([
      note("a", "2026-11-10", "First", 3),
    ]);
    const client = renderModal();
    await screen.findByText("First");

    vi.mocked(listGoalProgress).mockResolvedValueOnce([
      note("a", "2026-11-10", "First", 3),
      note("b", "2026-11-18", "Brand new note", 5),
    ]);
    await client.invalidateQueries({ queryKey: ["goal-progress"] });
    expect(await screen.findByText("Brand new note")).toBeInTheDocument();
  });
});

describe("GoalDetailModal closing", () => {
  function renderCard() {
    vi.mocked(listGoalProgress).mockResolvedValue([]);
    render(
      <QueryClientProvider client={makeClient()}>
        <GoalListView payload={{ goals: [goal] }} />
      </QueryClientProvider>,
    );
    const trigger = screen.getByRole("button", { name: "Run a marathon" });
    // A real tap focuses the button first; fireEvent.click does not.
    trigger.focus();
    fireEvent.click(trigger);
    return trigger;
  }

  it("closes on Escape and returns focus to the goal name", async () => {
    const trigger = renderCard();
    await screen.findByRole("dialog");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(trigger).toHaveFocus();
  });

  it("closes on the close button and returns focus", async () => {
    const trigger = renderCard();
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /close/i }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(trigger).toHaveFocus();
  });

  it("closes on a backdrop press and returns focus", async () => {
    const trigger = renderCard();
    const dialog = await screen.findByRole("dialog");
    const backdrop = dialog.parentElement as HTMLElement;
    fireEvent.mouseDown(backdrop);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(trigger).toHaveFocus();
  });
});
