import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SuggestionDetails } from "../../components/BellCard";
import { BellDropdown } from "../../components/BellDropdown";
import type { Suggestion } from "../../types/api";

const seedCheckBack = vi.hoisted(() =>
  vi.fn().mockResolvedValue({ status: "executed", message_id: "m1" }),
);

vi.mock("../../api/conversation", () => ({
  seedCoachingCheckBack: seedCheckBack,
}));

const hooks = vi.hoisted(() => ({
  suggestions: [] as Suggestion[],
  inbox: [] as Array<{
    id: string;
    kind: string;
    title: string;
    body: string;
    deep_link: string | null;
    created_at: string;
    read_at: string | null;
  }>,
  markRead: vi.fn().mockResolvedValue(undefined),
  dismissNotification: vi.fn().mockResolvedValue(undefined),
  approve: vi.fn(),
}));

vi.mock("../../hooks/useSuggestions", () => ({
  useSuggestions: () => ({
    suggestions: hooks.suggestions,
    count: hooks.suggestions.length,
    approve: hooks.approve,
    dismiss: vi.fn(),
    edit: vi.fn(),
  }),
}));

vi.mock("../../hooks/useNotificationInbox", () => ({
  useNotificationInbox: () => ({
    notifications: hooks.inbox,
    unreadCount: hooks.inbox.filter((notification) => !notification.read_at)
      .length,
    markRead: hooks.markRead,
    dismiss: hooks.dismissNotification,
  }),
}));

vi.mock("../../hooks/usePlanningSuggestions", () => ({
  usePlanningSuggestions: () => ({
    data: hooks.suggestions.filter(
      (s) => s.type === "task_update" || s.type === "tomorrow_candidate",
    ),
  }),
}));

afterEach(() => {
  hooks.suggestions = [];
  hooks.inbox = [];
  hooks.markRead.mockClear();
  hooks.dismissNotification.mockClear();
  hooks.approve.mockClear();
  seedCheckBack.mockClear();
});

function LocationPath() {
  return <p>{useLocation().pathname + useLocation().search}</p>;
}

function make(over: Partial<Suggestion>): Suggestion {
  return {
    id: "s1",
    type: "meal",
    body_text: "paneer bhurji",
    parsed_data: {
      meal_name: "paneer bhurji",
      total_kcal: 480,
      ingredients: [{ name: "paneer", qty: 200, unit: "g", kcal: 216 }],
    },
    goal_id: null,
    goal_name: null,
    input_source_id: "src-1",
    created_at: "2026-05-11T13:00:00Z",
    ...over,
  };
}

function wrap(children: React.ReactNode, initialEntries: string[] = ["/"]) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={initialEntries}>{children}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("BellCard new suggestion types", () => {
  it("renders meal totals and a Review on /fitness link", () => {
    render(wrap(<SuggestionDetails suggestion={make({})} />));
    expect(screen.getByText(/480 kcal/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /review on \/fitness/i });
    expect(link.getAttribute("href")).toContain("/fitness?suggestion=s1");
  });

  it("renders weight summary", () => {
    render(
      wrap(
        <SuggestionDetails
          suggestion={make({
            type: "weight",
            parsed_data: { weight_kg: 72.4, date: "2026-05-11" },
          })}
        />,
      ),
    );
    expect(screen.getByText(/72.4 kg/)).toBeInTheDocument();
  });

  it("renders workout summary", () => {
    render(
      wrap(
        <SuggestionDetails
          suggestion={make({
            type: "workout",
            parsed_data: { exercise_name: "run", duration_minutes: 30 },
          })}
        />,
      ),
    );
    expect(screen.getByText(/run/)).toBeInTheDocument();
    expect(screen.getByText(/30/)).toBeInTheDocument();
  });

  it("renders fitness_milestone summary", () => {
    render(
      wrap(
        <SuggestionDetails
          suggestion={make({
            type: "fitness_milestone",
            parsed_data: { title: "First pull-up", category: "strength" },
          })}
        />,
      ),
    );
    expect(screen.getByText(/First pull-up/)).toBeInTheDocument();
  });
});

describe("BellDropdown", () => {
  it("mixes a weekly item with suggestions by newest timestamp", () => {
    hooks.inbox = [
      {
        id: "weekly-1",
        kind: "weekly_reflection_ready",
        title: "Your weekly reflection is ready",
        body: "Look back on your week.",
        deep_link: "/journal?date=2026-08-02",
        created_at: "2026-08-02T16:30:00Z",
        read_at: null,
      },
    ];
    hooks.suggestions = [make({ created_at: "2026-08-02T16:00:00Z" })];

    render(wrap(<BellDropdown />));
    fireEvent.click(screen.getByLabelText(/Notifications/));

    const weeklyItem = screen.getAllByRole("article")[0];
    expect(weeklyItem).toHaveTextContent("Your weekly reflection is ready");
    expect(
      within(weeklyItem).queryByRole("button", { name: /Approve/i }),
    ).not.toBeInTheDocument();
  });

  it("keeps the bell dropdown within a narrow viewport", () => {
    hooks.suggestions = [make({})];
    render(wrap(<BellDropdown />));
    fireEvent.click(screen.getByLabelText(/Notifications/));

    expect(
      screen.getByText("Notifications").parentElement?.parentElement,
    ).toHaveClass("max-w-[calc(100vw-2rem)]");
  });

  it("marks a weekly item read before following its journal link", async () => {
    hooks.inbox = [
      {
        id: "weekly-1",
        kind: "weekly_reflection_ready",
        title: "Your weekly reflection is ready",
        body: "Look back on your week.",
        deep_link: "/journal?date=2026-08-02",
        created_at: "2026-08-02T16:30:00Z",
        read_at: null,
      },
    ];

    render(
      wrap(
        <>
          <BellDropdown />
          <LocationPath />
        </>,
      ),
    );
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(
      screen.getByRole("button", { name: "Your weekly reflection is ready" }),
    );

    await waitFor(() =>
      expect(screen.getByText("/journal?date=2026-08-02")).toBeInTheDocument(),
    );
    expect(hooks.markRead).toHaveBeenCalledWith("weekly-1");
  });

  it("dismisses a notification without opening it", async () => {
    hooks.inbox = [
      {
        id: "weekly-1",
        kind: "weekly_reflection_ready",
        title: "Your weekly reflection is ready",
        body: "Look back on your week.",
        deep_link: "/journal?date=2026-08-02",
        created_at: "2026-08-02T16:30:00Z",
        read_at: null,
      },
    ];
    render(wrap(<BellDropdown />));
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(
      screen.getByRole("button", { name: /dismiss weekly reflection/i }),
    );

    await waitFor(() =>
      expect(hooks.dismissNotification).toHaveBeenCalledWith("weekly-1"),
    );
    expect(hooks.markRead).not.toHaveBeenCalled();
    expect(screen.queryByText("Dismiss")).not.toBeInTheDocument();
  });

  it("opens a suggestion in a review modal instead of expanding it in the bell", () => {
    hooks.suggestions = [make({ type: "task", body_text: "Call amma" })];

    render(wrap(<BellDropdown />));
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(screen.getByRole("button", { name: "task: Call amma" }));

    expect(
      screen.getByRole("dialog", { name: /review task suggestion/i }),
    ).toBeInTheDocument();
    expect(screen.getByText("Call amma")).toBeInTheDocument();
  });

  it("returns focus to the bell after closing a review modal", async () => {
    hooks.suggestions = [make({ type: "task", body_text: "Call amma" })];
    render(wrap(<BellDropdown />));
    const bell = screen.getByLabelText(/Notifications/);
    fireEvent.click(bell);
    fireEvent.click(screen.getByRole("button", { name: "task: Call amma" }));
    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(bell).toHaveFocus());
  });
});

describe("coaching bell items (#179)", () => {
  it("orders check-back > candidate > offer before other suggestions and notifications", () => {
    hooks.suggestions = [
      make({
        id: "task-1",
        type: "task",
        body_text: "plain task suggestion",
        created_at: "2026-08-02T16:59:00Z",
        parsed_data: {},
      }),
      make({
        id: "offer-1",
        type: "coaching_offer",
        body_text: "plan offer body",
        created_at: "2026-08-02T16:50:00Z",
        parsed_data: { expires_at: "2099-01-01" },
      }),
      make({
        id: "candidate-1",
        type: "coaching_candidate",
        body_text: "candidate body",
        created_at: "2026-08-02T16:40:00Z",
        parsed_data: { expires_at: "2099-01-01" },
      }),
      make({
        id: "check-back-1",
        type: "coaching_check_back",
        body_text: "check-back body",
        created_at: "2026-08-02T16:30:00Z",
        parsed_data: { expires_at: "2099-01-01" },
      }),
    ];
    hooks.inbox = [
      {
        id: "weekly-1",
        kind: "weekly_reflection_ready",
        title: "Your weekly reflection is ready",
        body: "Look back on your week.",
        deep_link: "/journal?date=2026-08-02",
        created_at: "2026-08-02T17:00:00Z",
        read_at: null,
      },
    ];

    render(wrap(<BellDropdown />));
    fireEvent.click(screen.getByLabelText(/Notifications/));

    const orderedLabels = screen
      .getAllByRole("button")
      .map((element) => element.getAttribute("aria-label"))
      .filter(
        (label): label is string =>
          label !== null &&
          /^(Check-back|Candidate|Plan offer|task):/.test(label),
      );
    expect(orderedLabels).toEqual([
      "Check-back: check-back body",
      "Candidate: candidate body",
      "Plan offer: plan offer body",
      "task: plain task suggestion",
    ]);
  });

  it("opens a check-back by seeding the conversation and navigating home", async () => {
    hooks.suggestions = [
      make({
        id: "check-back-1",
        type: "coaching_check_back",
        body_text: "You said “Run twice this week”. How did it go?",
        parsed_data: { expires_at: "2099-01-01" },
      }),
    ];

    render(
      wrap(
        <>
          <BellDropdown />
          <LocationPath />
        </>,
        ["/planner"],
      ),
    );
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(
      screen.getByRole("button", {
        name: "Check-back: You said “Run twice this week”. How did it go?",
      }),
    );

    await waitFor(() =>
      expect(seedCheckBack).toHaveBeenCalledWith("check-back-1"),
    );
    await waitFor(() => expect(screen.getByText("/")).toBeInTheDocument());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows the candidate review copy and approves it as a promise", async () => {
    const approveSpy = vi.fn().mockResolvedValue(undefined);
    hooks.suggestions = [
      make({
        id: "candidate-1",
        type: "coaching_candidate",
        body_text:
          "You wrote: “I should run more” — did you mean that as a promise?",
        parsed_data: { expires_at: "2099-01-01" },
      }),
    ];
    hooks.approve = approveSpy;
    render(wrap(<BellDropdown />));
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(screen.getByRole("button", { name: /^Candidate:/ }));

    expect(
      screen.getByRole("dialog", {
        name: /review coaching_candidate suggestion/i,
      }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Make it a promise" }));
    await waitFor(() => expect(approveSpy).toHaveBeenCalledWith("candidate-1"));
  });

  it("shows the offer review copy", () => {
    hooks.suggestions = [
      make({
        id: "offer-1",
        type: "coaching_offer",
        body_text:
          "Your week reads busy — run in the mornings so you don't miss them?",
        parsed_data: { expires_at: "2099-01-01" },
      }),
    ];
    render(wrap(<BellDropdown />));
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(screen.getByRole("button", { name: /^Plan offer:/ }));

    expect(screen.getByText("Talk this through?")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Talk it through" }),
    ).toBeInTheDocument();
  });
});
