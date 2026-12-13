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

const seedReview = vi.hoisted(() =>
  vi.fn().mockResolvedValue({ status: "executed", message_id: "m2" }),
);

vi.mock("../../api/conversation", () => ({
  seedCoachingCheckBack: seedCheckBack,
}));

vi.mock("../../components/useConversationSpine", () => ({
  useConversationSpine: () => ({ startSuggestionReview: seedReview }),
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
  dismiss: vi.fn().mockResolvedValue(undefined),
  updateAccount: vi.fn().mockResolvedValue({}),
}));

vi.mock("../../api/finance", async (orig) => ({
  ...(await orig<typeof import("../../api/finance")>()),
  updateAccount: hooks.updateAccount,
}));

vi.mock("../../hooks/useSuggestions", () => ({
  useSuggestions: () => ({
    suggestions: hooks.suggestions,
    count: hooks.suggestions.length,
    approve: hooks.approve,
    dismiss: hooks.dismiss,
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
  hooks.dismiss.mockClear();
  hooks.updateAccount.mockClear();
  seedCheckBack.mockClear();
  seedReview.mockClear();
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

/** Render the bell with a location probe and an optional expansion spy. */
function renderBell(initialEntries: string[] = ["/"]) {
  const onOpenConversation = vi.fn();
  render(
    wrap(
      <>
        <BellDropdown onOpenConversation={onOpenConversation} />
        <LocationPath />
      </>,
      initialEntries,
    ),
  );
  return onOpenConversation;
}

function openBell() {
  fireEvent.click(screen.getByLabelText(/Notifications/));
}

describe("BellCard new suggestion types", () => {
  it("renders meal totals and a Review link that opens the suggestion", () => {
    render(wrap(<SuggestionDetails suggestion={make({})} />));
    expect(screen.getByText(/480 kcal/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /^review/i });
    expect(link.getAttribute("href")).toBe("/?suggestion=s1");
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
  it("focuses the first item when the bell opens, but not when the list refetches", () => {
    hooks.suggestions = [make({ id: "s1" }), make({ id: "s2" })];
    const view = render(wrap(<BellDropdown />));

    openBell();
    const panel = screen.getByText("Notifications", {
      selector: "span",
    }).parentElement?.parentElement as HTMLElement;
    const first = panel.querySelector<HTMLElement>(
      'button, [href], input, [tabindex]:not([tabindex="-1"])',
    );
    expect(first).not.toBeNull();
    expect(first).toHaveFocus();

    // The owner moves on to a later control; a refetch with new data must not
    // pull focus back to the first item.
    const second = panel.querySelectorAll<HTMLElement>("button, [href]")[1];
    second?.focus();
    hooks.suggestions = [
      make({ id: "s1" }),
      make({ id: "s2" }),
      make({ id: "s3" }),
    ];
    view.rerender(wrap(<BellDropdown />));

    expect(first).not.toHaveFocus();
    expect(second).toHaveFocus();
  });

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

    renderBell();
    openBell();

    const weeklyItem = screen.getAllByRole("article")[0];
    expect(weeklyItem).toHaveTextContent("Your weekly reflection is ready");
    expect(
      within(weeklyItem).queryByRole("button", { name: /Approve/i }),
    ).not.toBeInTheDocument();
  });

  it("keeps the bell dropdown within a narrow viewport", () => {
    hooks.suggestions = [make({})];
    renderBell();
    openBell();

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

    renderBell();
    openBell();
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
    renderBell();
    openBell();
    fireEvent.click(
      screen.getByRole("button", { name: /dismiss weekly reflection/i }),
    );

    await waitFor(() =>
      expect(hooks.dismissNotification).toHaveBeenCalledWith("weekly-1"),
    );
    expect(hooks.markRead).not.toHaveBeenCalled();
    expect(screen.queryByText("Dismiss")).not.toBeInTheDocument();
  });

  it("opens a task suggestion as a review in the Conversation", async () => {
    hooks.suggestions = [make({ type: "task", body_text: "Call amma" })];

    const onOpenConversation = renderBell(["/planner"]);
    openBell();
    fireEvent.click(screen.getByRole("button", { name: "task: Call amma" }));

    await waitFor(() => expect(seedReview).toHaveBeenCalledWith("s1"));
    await waitFor(() => expect(screen.getByText("/")).toBeInTheDocument());
    expect(onOpenConversation).toHaveBeenCalledOnce();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens a health suggestion in the same rail review", async () => {
    hooks.suggestions = [
      make({
        id: "health-1",
        type: "physical_health_issue",
        body_text: "Knee pain after running",
        parsed_data: { issue_name: "Knee pain" },
      }),
    ];

    const onOpenConversation = renderBell(["/journal"]);
    openBell();
    fireEvent.click(
      screen.getByRole("button", {
        name: "physical_health_issue: Knee pain after running",
      }),
    );

    await waitFor(() => expect(seedReview).toHaveBeenCalledWith("health-1"));
    await waitFor(() => expect(screen.getByText("/")).toBeInTheDocument());
    expect(onOpenConversation).toHaveBeenCalledOnce();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("refreshes the bell instead of navigating when the review cannot open", async () => {
    seedReview.mockRejectedValueOnce(new Error("already resolved"));
    hooks.suggestions = [make({ type: "task", body_text: "Call amma" })];

    const onOpenConversation = renderBell(["/planner"]);
    openBell();
    fireEvent.click(screen.getByRole("button", { name: "task: Call amma" }));

    await waitFor(() => expect(seedReview).toHaveBeenCalledWith("s1"));
    expect(screen.getByText("/planner")).toBeInTheDocument();
    expect(onOpenConversation).not.toHaveBeenCalled();
  });
});

describe("coaching bell items (#179)", () => {
  it("orders check-back > offer before other suggestions and notifications", () => {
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

    renderBell();
    openBell();

    const orderedLabels = screen
      .getAllByRole("button")
      .map((element) => element.getAttribute("aria-label"))
      .filter(
        (label): label is string =>
          label !== null && /^(Check-back|Plan offer|task):/.test(label),
      );
    expect(orderedLabels).toEqual([
      "Check-back: check-back body",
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

    const onOpenConversation = renderBell(["/planner"]);
    openBell();
    fireEvent.click(
      screen.getByRole("button", {
        name: "Check-back: You said “Run twice this week”. How did it go?",
      }),
    );

    await waitFor(() =>
      expect(seedCheckBack).toHaveBeenCalledWith("check-back-1"),
    );
    await waitFor(() => expect(screen.getByText("/")).toBeInTheDocument());
    expect(seedReview).not.toHaveBeenCalled();
    expect(onOpenConversation).toHaveBeenCalledOnce();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens a coaching offer in the rail review like any other suggestion", async () => {
    hooks.suggestions = [
      make({
        id: "offer-1",
        type: "coaching_offer",
        body_text:
          "Your week reads busy — run in the mornings so you don't miss them?",
        parsed_data: { expires_at: "2099-01-01" },
      }),
    ];

    renderBell();
    openBell();
    fireEvent.click(screen.getByRole("button", { name: /^Plan offer:/ }));

    await waitFor(() => expect(seedReview).toHaveBeenCalledWith("offer-1"));
    expect(seedCheckBack).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("Money questions in the bell (finance_review)", () => {
  function money(over: Partial<Suggestion>): Suggestion {
    return make({
      type: "finance_review",
      input_source_id: null,
      parsed_data: {
        ref_type: "row",
        ref_id: "t1",
        transaction_id: "t1",
        queue_remaining: 0,
      },
      ...over,
    });
  }

  it("sits after every other item, account questions before row questions", () => {
    hooks.suggestions = [
      money({
        id: "row-1",
        body_text: "₹3,883 at Sri Sita Rama Fuels — fuel or travel?",
        created_at: "2026-08-02T17:30:00Z",
      }),
      make({
        id: "task-1",
        type: "task",
        body_text: "plain task suggestion",
        created_at: "2026-08-02T16:00:00Z",
        parsed_data: {},
      }),
      money({
        id: "acct-1",
        body_text: "Is HDFC Bank ••9556 yours? 44 payments wait on this.",
        created_at: "2026-08-02T15:00:00Z",
        parsed_data: { ref_type: "account", ref_id: "a1", queue_remaining: 0 },
      }),
    ];

    renderBell();
    openBell();

    const labels = screen
      .getAllByRole("button")
      .map((element) => element.getAttribute("aria-label"))
      .filter(
        (label): label is string =>
          label !== null && /^(Money|task):/.test(label),
      );
    expect(labels).toEqual([
      "task: plain task suggestion",
      "Money: Is HDFC Bank ••9556 yours? 44 payments wait on this.",
      "Money: ₹3,883 at Sri Sita Rama Fuels — fuel or travel?",
    ]);
  });

  it("ranks a renewal prompt above every Money question", () => {
    hooks.suggestions = [
      money({
        id: "row-1",
        body_text: "₹3,883 at HP — fuel or travel?",
        created_at: "2026-08-02T17:30:00Z",
      }),
      make({
        id: "renewal-1",
        type: "finance_renewal",
        input_source_id: null,
        body_text: "Prime renews on 25 Nov (₹1,499).",
        created_at: "2026-08-02T10:00:00Z",
        parsed_data: { bill_id: "b1", cycle: "2026-11-25" },
      }),
      money({
        id: "acct-1",
        body_text: "Is HDFC Bank ••9556 yours?",
        created_at: "2026-08-02T15:00:00Z",
        parsed_data: { ref_type: "account", ref_id: "a1", queue_remaining: 0 },
      }),
    ];

    renderBell();
    openBell();

    const labels = screen
      .getAllByRole("button")
      .map((element) => element.getAttribute("aria-label"))
      .filter(
        (label): label is string =>
          label !== null && /^(Money|Renewal):/.test(label),
      );
    expect(labels).toEqual([
      "Renewal: Prime renews on 25 Nov (₹1,499).",
      "Money: Is HDFC Bank ••9556 yours?",
      "Money: ₹3,883 at HP — fuel or travel?",
    ]);
  });

  it("opens a Money question in the Conversation like any other review", async () => {
    hooks.suggestions = [
      money({ id: "money-1", body_text: "₹3,883 at HP — fuel or travel?" }),
    ];

    const onOpenConversation = renderBell(["/money"]);
    openBell();
    fireEvent.click(
      screen.getByRole("button", {
        name: "Money: ₹3,883 at HP — fuel or travel?",
      }),
    );

    await waitFor(() => expect(seedReview).toHaveBeenCalledWith("money-1"));
    await waitFor(() => expect(screen.getByText("/")).toBeInTheDocument());
    expect(onOpenConversation).toHaveBeenCalledOnce();
    expect(seedCheckBack).not.toHaveBeenCalled();
  });

  it("says how many more wait on Money instead of listing them", async () => {
    hooks.suggestions = [
      money({
        id: "money-1",
        parsed_data: { ref_type: "row", ref_id: "t1", queue_remaining: 41 },
      }),
    ];

    renderBell();
    openBell();
    fireEvent.click(screen.getByText("41 more on Money ›"));

    await waitFor(() =>
      expect(screen.getByText("/money?filter=review")).toBeInTheDocument(),
    );
  });

  it("shows no more-on-Money line when the bell holds every question", () => {
    hooks.suggestions = [money({ id: "money-1" })];

    renderBell();
    openBell();

    expect(screen.queryByText(/more on Money/)).not.toBeInTheDocument();
  });
});

describe("Statement unlock in the bell (statement_unlock)", () => {
  const fact = () =>
    make({
      id: "su-1",
      type: "statement_unlock",
      input_source_id: null,
      body_text: "Your date of birth",
      parsed_data: {
        need: "fact",
        key: "date_of_birth:",
        field: "date_of_birth",
        scope: null,
        label: "Your date of birth",
        statements: [
          {
            kind: "card",
            statement_id: "st1",
            account_id: "a1",
            name: "SBI Card",
          },
        ],
        still_locked: false,
        resolved_by: null,
      },
    });

  it("answers in place: no navigation, no chat, no open route", () => {
    hooks.suggestions = [fact()];
    const onOpenConversation = renderBell();
    openBell();

    expect(screen.getByLabelText("Your date of birth")).toBeVisible();
    expect(screen.getByRole("button", { name: "Save" })).toBeVisible();
    expect(seedReview).not.toHaveBeenCalled();
    expect(seedCheckBack).not.toHaveBeenCalled();
    expect(onOpenConversation).not.toHaveBeenCalled();
    expect(screen.queryByText(/settings=statements/)).not.toBeInTheDocument();
  });
});

describe("Card name in the bell (card_name)", () => {
  const card = () =>
    make({
      id: "cn-1",
      type: "card_name",
      input_source_id: null,
      body_text: "What do you call HDFC Bank Credit Card ••6148?",
      parsed_data: {
        account_id: "a6148",
        name: "HDFC Bank Credit Card ••6148",
        last4: "6148",
        institution: "hdfc",
      },
    });

  it("asks the question and answers in place with a name", async () => {
    hooks.suggestions = [card()];
    const onOpenConversation = renderBell();
    openBell();

    expect(
      screen.getByText("What do you call HDFC Bank Credit Card ••6148?"),
    ).toBeVisible();
    const field = screen.getByLabelText("Card name");
    expect(field).toHaveValue("");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

    fireEvent.change(field, { target: { value: "Millennia" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(hooks.updateAccount).toHaveBeenCalledWith("a6148", {
        name: "Millennia",
      }),
    );
    expect(seedReview).not.toHaveBeenCalled();
    expect(onOpenConversation).not.toHaveBeenCalled();
  });

  it("dismisses without opening anything", async () => {
    hooks.suggestions = [card()];
    renderBell();
    openBell();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));

    await waitFor(() => expect(hooks.dismiss).toHaveBeenCalledWith("cn-1"));
    expect(hooks.updateAccount).not.toHaveBeenCalled();
    expect(seedReview).not.toHaveBeenCalled();
  });
});
