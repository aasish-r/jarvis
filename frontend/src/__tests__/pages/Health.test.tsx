import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useEffect } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConversationEvent } from "../../types/conversation";
import type {
  HealthCardData,
  HealthDay,
  HealthPage,
} from "../../types/healthPage";

const mocks = vi.hoisted(() => ({
  surface: {
    screens: [] as { view_id: string; props: Record<string, unknown> }[][],
    loading: false,
    add: vi.fn(),
    remove: vi.fn(),
    has: () => false,
  },
  getHealthPage: vi.fn(),
  getHealthDay: vi.fn(),
  getMeals: vi.fn(),
  getDashboard: vi.fn(),
  placeHealthCard: vi.fn(),
  streamTurn: vi.fn(),
  healthApi: {
    get profileUserId(): string | undefined {
      return mocks.profile.profileUserId;
    },
    resolveHealthIssue: vi.fn(),
    reopenHealthIssue: vi.fn(),
    deleteHealthIssue: vi.fn(),
    restoreHealthIssue: vi.fn(),
    errorMessage: () => "Couldn’t save",
  },
  profile: {
    profiles: [] as unknown[],
    profileUserId: undefined as string | undefined,
    profile: undefined as unknown,
    role: "owner" as string,
    setProfileUserId: vi.fn(),
  },
}));

vi.mock("../../hooks/useSurface", () => ({
  useSurface: () => mocks.surface,
}));
vi.mock("../../viewComponents", () => ({
  ViewComponentHost: ({ componentId }: { componentId: string }) => (
    <div data-testid="host">{componentId}</div>
  ),
}));
vi.mock("../../api/healthPage", () => ({
  getHealthPage: mocks.getHealthPage,
  getHealthDay: mocks.getHealthDay,
  placeHealthCard: mocks.placeHealthCard,
}));
vi.mock("../../api/fitness", () => ({
  getMeals: mocks.getMeals,
  getDashboard: mocks.getDashboard,
}));
vi.mock("../../api/conversation", () => ({
  getConversation: vi.fn(async () => ({
    id: "c1",
    status: "active",
    messages: [],
  })),
  streamTurn: mocks.streamTurn,
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: () => mocks.profile,
  HealthProfileProvider: ({ children }: { children: React.ReactNode }) =>
    children,
}));
vi.mock("../../hooks/useHealthApi", () => ({
  useHealthApi: () => mocks.healthApi,
}));
// The card's own render belongs to its component tests; the page only passes props.
vi.mock("../../components/health/HealthCard", () => ({
  HealthCard: ({
    card,
    onArchive,
    onDone,
    onDelete,
  }: {
    card: HealthCardData;
    onArchive?: () => void;
    onDone?: () => void;
    onDelete?: () => void;
  }) => (
    <article aria-label={card.title}>
      <h2>{card.title}</h2>
      <button onClick={() => onArchive?.()}>Archive {card.title}</button>
      {onDone ? <button onClick={onDone}>Done {card.title}</button> : null}
      {onDelete ? (
        <button onClick={onDelete}>Delete {card.title}</button>
      ) : null}
    </article>
  ),
}));

import { Health } from "../../pages/Health";
import { ToastProvider } from "../../ui";
import { applyEffects } from "../../lib/effects";
import { useConversation } from "../../hooks/useConversation";
import App from "../../App";

const auth = vi.hoisted(() => ({ user: { id: "u1", name: "Test" } }));
vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({
    user: auth.user,
    loading: false,
    error: null,
    retry: vi.fn(),
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    mustChangePassword: false,
    requestPasswordReset: vi.fn(),
    changePassword: vi.fn(),
  }),
}));
vi.mock("../../components/AppShell", () => ({
  AppShell: () => <Outlet />,
}));
vi.mock("../../pages/Focus", () => ({
  Focus: () => <h1>Focus blocks</h1>,
}));

function card(key: string, title: string, extra: Partial<HealthCardData> = {}) {
  return {
    key,
    kind: "weight",
    title,
    value: null,
    sentence: null,
    chart: null,
    footer: [],
    empty_line: null,
    chip: null,
    pinned: false,
    needs_attention: false,
    last_activity: null,
    goal: null,
    ...extra,
  } as HealthCardData;
}

function page(extra: Partial<HealthPage> = {}): HealthPage {
  return {
    owner_id: "u1",
    is_owner: true,
    generated_at: "2026-12-02T08:00:00Z",
    needs_attention: [],
    cards: [],
    hidden: [],
    resolved: [],
    day_one: false,
    prompts: [],
    ...extra,
  };
}

const TODAY = "2026-12-14";

function dayRead(extra: Partial<HealthDay> = {}): HealthDay {
  const date = extra.date ?? TODAY;
  // Mirrors `week_of`: the newest pill is today minus whole weeks.
  const back = Math.floor(
    (Date.parse(`${TODAY}T12:00:00Z`) - Date.parse(`${date}T12:00:00Z`)) /
      86_400_000 /
      7,
  );
  const dates = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(`${TODAY}T12:00:00Z`);
    d.setUTCDate(d.getUTCDate() - 7 * back - (6 - i));
    return d.toISOString().slice(0, 10);
  });
  return {
    owner_id: "u1",
    date,
    today: TODAY,
    week: dates.map((d) => ({ date: d, logged: false })),
    kinds: ["weight", "food", "sleep", "activity"],
    kcal: null,
    protein_g: null,
    sleep_minutes: null,
    steps: null,
    weight_kg: null,
    episodes: [],
    cycle_line: null,
    ...extra,
  };
}

function LocationProbe() {
  const location = useLocation();
  return (
    <output data-testid="loc">{location.pathname + location.search}</output>
  );
}

function renderPage(
  client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  }),
  entry = "/health",
) {
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[entry]}>
          <Routes>
            <Route path="/health" element={<Health />} />
            <Route path="/health/access" element={<h1>Sharing page</h1>} />
          </Routes>
          <LocationProbe />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("Health page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.profile.profiles = [];
    mocks.profile.profileUserId = undefined;
    mocks.profile.profile = undefined;
    mocks.profile.role = "owner";
    mocks.placeHealthCard.mockResolvedValue(undefined);
    mocks.surface.screens = [];
    mocks.getHealthDay.mockImplementation(async (day?: string) =>
      dayRead({ date: day ?? TODAY }),
    );
    mocks.getMeals.mockResolvedValue({ meals: [] });
    mocks.getDashboard.mockResolvedValue({ workouts: [] });
  });

  it("shows a week strip and a Day card under Needs attention, with Trends above the cards (AC1)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({ cards: [card("weight", "Weight")] }),
    );
    mocks.getHealthDay.mockResolvedValue(
      dayRead({
        kcal: 1850,
        protein_g: 92,
        weight_kg: 72.4,
        sleep_minutes: 440,
        episodes: [
          {
            issue_id: "k",
            title: "Knee ache",
            severity: 3,
            card_key: "condition:k",
          },
        ],
      }),
    );
    mocks.getMeals.mockResolvedValue({
      meals: [
        {
          id: "m1",
          meal_type: "breakfast",
          meal_name: "Oats",
          total_kcal: 350,
          is_skipped: false,
          ingredients: [],
        },
      ],
    });
    renderPage();

    const card0 = await screen.findByLabelText("Day Mon 14 Dec");
    expect(await screen.findByText("Breakfast — Oats")).toBeVisible();
    expect(card0).toHaveTextContent("1850 kcal · 92 g protein");
    expect(card0).toHaveTextContent("Slept 7h 20m");
    expect(card0).toHaveTextContent("72.4 kg");
    expect(card0).toHaveTextContent("Knee ache · severity 3");
    expect(screen.getAllByRole("button", { pressed: true })).toHaveLength(1);
    expect(screen.getByRole("heading", { name: "Trends" })).toBeVisible();
  });

  it("falls back to today when the address names a day the server refuses", async () => {
    mocks.getHealthPage.mockResolvedValue(page());
    mocks.getHealthDay.mockImplementation(async (day?: string) => {
      if (day === "2999-01-01") {
        throw Object.assign(new Error("Unprocessable"), {
          response: { status: 422 },
        });
      }
      return dayRead({ date: day ?? TODAY });
    });
    renderPage(undefined, "/health?day=2999-01-01");

    expect(await screen.findByLabelText("Day Mon 14 Dec")).toBeVisible();
    expect(screen.getByRole("group", { name: "Week" })).toBeVisible();
    expect(screen.getByTestId("loc")).not.toHaveTextContent("day=");
  });

  it("opens with the day in the address, and picking a day updates the address (AC10, AC3)", async () => {
    mocks.getHealthPage.mockResolvedValue(page());
    renderPage(undefined, "/health?day=2026-12-05");

    expect(await screen.findByLabelText("Day Sat 5 Dec")).toBeVisible();
    expect(mocks.getHealthDay).toHaveBeenCalledWith("2026-12-05", undefined);

    fireEvent.click(screen.getByRole("button", { name: "Next week" }));
    await screen.findByLabelText("Day Sat 12 Dec");
    expect(screen.getByTestId("loc")).toHaveTextContent("day=2026-12-12");
    // The strip now ends today, so › is unavailable.
    expect(screen.getByRole("button", { name: "Next week" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Today" }));
    await screen.findByLabelText("Day Mon 14 Dec");
    expect(screen.getByTestId("loc")).not.toHaveTextContent("day=");

    fireEvent.click(
      screen.getByRole("button", { name: "Friday, December 11" }),
    );
    await screen.findByLabelText("Day Fri 11 Dec");
    expect(screen.getByTestId("loc")).toHaveTextContent("day=2026-12-11");
    fireEvent.click(screen.getByRole("button", { name: "Today" }));
    await screen.findByLabelText("Day Mon 14 Dec");
    expect(
      screen.queryByRole("button", { name: "Today" }),
    ).not.toBeInTheDocument();
  });

  it("keeps the profile query parameter when it picks a day (AC10)", async () => {
    mocks.getHealthPage.mockResolvedValue(page());
    renderPage(undefined, "/health?profile=u2");
    await screen.findByLabelText("Day Mon 14 Dec");
    fireEvent.click(
      screen.getByRole("button", { name: "Friday, December 11" }),
    );
    await screen.findByLabelText("Day Fri 11 Dec");
    expect(screen.getByTestId("loc")).toHaveTextContent("profile=u2");
    expect(screen.getByTestId("loc")).toHaveTextContent("day=2026-12-11");
  });

  it("refreshes the Day card and its dot when a Conversation turn logs something, through the fitness Effect (AC8)", async () => {
    mocks.getHealthPage.mockResolvedValue(page());
    let state = dayRead();
    mocks.getHealthDay.mockImplementation(async () => state);
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    renderPage(client);
    expect(
      await screen.findByText("Nothing logged on Mon 14 Dec."),
    ).toBeVisible();
    expect(screen.queryByTestId("day-dot")).not.toBeInTheDocument();

    state = dayRead({
      weight_kg: 72.4,
      week: dayRead().week.map((p) => ({ ...p, logged: p.date === TODAY })),
    });
    await act(async () => {
      await applyEffects(client, ["fitness"]);
    });

    expect(await screen.findByText("72.4 kg")).toBeVisible();
    expect(screen.getByTestId("day-dot")).toBeInTheDocument();
  });

  it("is one column with no text box, Capture button or pending-meal card, and omits Needs attention when empty (AC3, AC9)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        cards: [card("weight", "Weight")],
      }),
    );
    renderPage();

    expect(
      await screen.findByRole("article", { name: "Weight" }),
    ).toBeVisible();
    expect(screen.queryByLabelText("Today")).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /capture/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/log concern/i)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Trends" })).toBeVisible();
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
  });

  it("shows views added to Health from the surfaces setting, each with Remove from Health (#576 AC9)", async () => {
    mocks.surface.screens = [[{ view_id: "fitness.weight_trend", props: {} }]];
    mocks.getHealthPage.mockResolvedValue(
      page({ cards: [card("weight", "Weight")] }),
    );
    renderPage();

    expect(await screen.findByTestId("added-view")).toHaveAttribute(
      "data-component-id",
      "fitness.weight_trend",
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove from Health" }));
    expect(mocks.surface.remove).toHaveBeenCalledWith(
      "fitness.weight_trend",
      expect.any(String),
    );
  });

  it("shows at most 3 Needs attention rows, each linking to its card or visit brief (AC9)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        needs_attention: [
          {
            text: "Knee ache: 3 episodes this week",
            card_key: "condition:k",
            brief_id: null,
          },
          {
            text: "Cardiology Friday: brief ready",
            card_key: null,
            brief_id: "b1",
          },
          { text: "Weight is behind pace", card_key: "weight", brief_id: null },
          { text: "A fourth row", card_key: "sleep", brief_id: null },
        ],
        cards: [card("condition:k", "Knee ache"), card("weight", "Weight")],
      }),
    );
    renderPage();

    const section = await screen.findByRole("region", {
      name: "Needs attention",
    });
    expect(section).toHaveTextContent("Knee ache: 3 episodes this week");
    expect(section).not.toHaveTextContent("A fourth row");
    expect(
      screen.getByRole("link", { name: "Cardiology Friday: brief ready" }),
    ).toHaveAttribute("href", "/health/visit-brief?brief=b1");
    expect(
      screen.getByRole("button", { name: "Weight is behind pace" }),
    ).toBeVisible();
  });

  it("renders cards in the order the page read model returns them (AC8)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        cards: [
          card("sleep", "Sleep"),
          card("weight", "Weight"),
          card("food", "Food"),
        ],
      }),
    );
    renderPage();
    await screen.findByRole("article", { name: "Sleep" });
    expect(
      screen.getAllByRole("article").map((el) => el.getAttribute("aria-label")),
    ).toEqual(["Sleep", "Weight", "Food"]);
  });

  it("Archive names a card on the Hidden line, and Show brings it back (AC5)", async () => {
    let state = page({
      cards: [card("weight", "Weight"), card("sleep", "Sleep")],
    });
    mocks.getHealthPage.mockImplementation(async () => state);
    mocks.placeHealthCard.mockImplementation(
      async (key: string, placement: { hidden?: boolean }) => {
        const all = [
          ...state.cards,
          ...state.hidden.map((h) => card(h.key, h.title)),
        ];
        if (placement.hidden === true) {
          const gone = all.find((c) => c.key === key)!;
          state = page({
            cards: all.filter((c) => c.key !== key),
            hidden: [{ key, title: gone.title }],
          });
        } else {
          state = page({ cards: all });
        }
      },
    );
    renderPage();
    await screen.findByRole("article", { name: "Weight" });

    fireEvent.click(screen.getByRole("button", { name: "Archive Weight" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("article", { name: "Weight" }),
      ).not.toBeInTheDocument(),
    );
    expect(mocks.placeHealthCard).toHaveBeenCalledWith(
      "weight",
      { hidden: true },
      undefined,
    );
    expect(screen.getByText(/Hidden: Weight/)).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Show Weight" }));
    expect(
      await screen.findByRole("article", { name: "Weight" }),
    ).toBeVisible();
    expect(screen.queryByText(/Hidden:/)).not.toBeInTheDocument();
  });

  it("Done moves a condition to the Resolved line and Reopen brings it back (AC5)", async () => {
    let state = page({ cards: [card("condition:k", "Knee ache")] });
    mocks.getHealthPage.mockImplementation(async () => state);
    mocks.healthApi.resolveHealthIssue.mockImplementation(async () => {
      state = page({ resolved: [{ id: "k", title: "Knee ache" }] });
    });
    mocks.healthApi.reopenHealthIssue.mockImplementation(async () => {
      state = page({ cards: [card("condition:k", "Knee ache")] });
    });
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Done Knee ache" }),
    );
    expect(mocks.healthApi.resolveHealthIssue).toHaveBeenCalledWith("k");
    expect(await screen.findByText(/Resolved: Knee ache/)).toBeVisible();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Reopen Knee ache" }));
    expect(
      await screen.findByRole("article", { name: "Knee ache" }),
    ).toBeVisible();
    expect(mocks.healthApi.reopenHealthIssue).toHaveBeenCalledWith("k");
  });

  it("Delete removes a condition at once with an Undo toast, and Undo brings it back (AC6)", async () => {
    let state = page({ cards: [card("condition:k", "Knee ache")] });
    mocks.getHealthPage.mockImplementation(async () => state);
    mocks.healthApi.deleteHealthIssue.mockImplementation(async () => {
      state = page();
    });
    mocks.healthApi.restoreHealthIssue.mockImplementation(async () => {
      state = page({ cards: [card("condition:k", "Knee ache")] });
    });
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Delete Knee ache" }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("article")).not.toBeInTheDocument(),
    );
    expect(mocks.healthApi.deleteHealthIssue).toHaveBeenCalledWith("k");
    // No confirmation dialog stands in the way.
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(
      await screen.findByRole("article", { name: "Knee ache" }),
    ).toBeVisible();
    expect(mocks.healthApi.restoreHealthIssue).toHaveBeenCalledWith("k");
  });

  it("puts the card back and says so plainly when a delete fails (AC17)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({ cards: [card("condition:k", "Knee ache")] }),
    );
    mocks.healthApi.deleteHealthIssue.mockRejectedValue(new Error("500"));
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Delete Knee ache" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn’t delete Knee ache. It is still here.",
    );
    expect(
      await screen.findByRole("article", { name: "Knee ache" }),
    ).toBeVisible();
  });

  it("offers Delete and Done only on condition cards", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        cards: [card("weight", "Weight"), card("condition:k", "Knee ache")],
      }),
    );
    renderPage();
    await screen.findByRole("article", { name: "Weight" });
    expect(
      screen.queryByRole("button", { name: "Delete Weight" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Delete Knee ache" }),
    ).toBeVisible();
  });

  it("shows the Resolved line under the cards (AC14)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        cards: [card("weight", "Weight")],
        resolved: [
          { id: "h1", title: "Tension headache" },
          { id: "h2", title: "Sore wrist" },
        ],
      }),
    );
    renderPage();
    expect(
      await screen.findByText("Resolved: Tension headache, Sore wrist"),
    ).toBeVisible();
  });

  it("shows only the day-one card with examples and a Health Connect link when there is no data (AC10)", async () => {
    mocks.getHealthPage.mockResolvedValue(page({ day_one: true }));
    renderPage();

    expect(await screen.findByLabelText("Get started")).toBeVisible();
    expect(screen.getByText(/Had oats and coffee/)).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Health Connect" }),
    ).toHaveAttribute("href", "/settings/connections");
    expect(screen.queryByLabelText("Today")).not.toBeInTheDocument();
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
  });

  it("shows a first-of-its-kind card from a Conversation turn without remounting the page (AC11)", async () => {
    let state = page({ day_one: true });
    mocks.getHealthPage.mockImplementation(async () => state);
    mocks.streamTurn.mockImplementation(
      async (_message: string, onEvent: (e: ConversationEvent) => void) => {
        // The turn logs a first weigh-in and declares the `fitness` Effect.
        state = page({
          cards: [card("weight", "Weight")],
        });
        onEvent({ type: "data_changed", effects: ["fitness"] });
      },
    );

    const turn = {} as { send: (message: string) => Promise<boolean> };
    function Harness() {
      const { send } = useConversation();
      useEffect(() => {
        turn.send = send;
      }, [send]);
      return <Health />;
    }
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { container } = render(
      <QueryClientProvider client={client}>
        <ToastProvider>
          <MemoryRouter>
            <Harness />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByLabelText("Get started")).toBeVisible();
    const pageRoot = container.firstElementChild;

    await act(async () => {
      await turn.send("weighed 72.4 kg this morning");
    });

    expect(
      await screen.findByRole("article", { name: "Weight" }),
    ).toBeVisible();
    expect(screen.queryByLabelText("Get started")).not.toBeInTheDocument();
    // Same DOM node: the page was refreshed in place, not remounted.
    expect(container.firstElementChild).toBe(pageRoot);
  });

  it("switches the profile pill to a family member's shared record and reaches sharing management (AC13)", async () => {
    mocks.profile.profiles = [
      { user_id: "u1", name: "Aram", role: "owner", period_role: "none" },
      { user_id: "u2", name: "Maya", role: "viewer", period_role: "none" },
    ];
    mocks.profile.profileUserId = "u2";
    mocks.profile.profile = mocks.profile.profiles[1];
    mocks.profile.role = "viewer";
    mocks.getHealthPage.mockResolvedValue(
      page({
        owner_id: "u2",
        is_owner: false,
        cards: [card("condition:c", "Migraine")],
      }),
    );
    renderPage();

    expect(
      await screen.findByRole("article", { name: "Migraine" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("article", { name: "Weight" }),
    ).not.toBeInTheDocument();
    expect(mocks.getHealthPage).toHaveBeenCalledWith("u2");

    fireEvent.click(screen.getByRole("button", { name: "Health profile" }));
    fireEvent.click(
      await screen.findByRole("menuitem", { name: "Your health" }),
    );
    expect(mocks.profile.setProfileUserId).toHaveBeenCalledWith("u1");

    fireEvent.click(screen.getByRole("button", { name: "Health profile" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Sharing…" }));
    expect(
      await screen.findByRole("heading", { name: "Sharing page" }),
    ).toBeVisible();
  });

  it("fits a narrow viewport: one shrinkable column with no fixed width (AC15)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({ cards: [card("weight", "Weight")] }),
    );
    const { container } = renderPage();
    await screen.findByRole("article", { name: "Weight" });
    const column = container.firstElementChild as HTMLElement;
    expect(column.className).toContain("max-w-[720px]");
    expect(column.className).toContain("min-w-0");
    expect(column.className).toContain("w-full");
    expect(column.className).not.toMatch(/(^|\s)(w-\[|min-w-\[)/);
  });
});

describe("old links", () => {
  beforeEach(() => {
    mocks.getHealthPage.mockResolvedValue(page({ day_one: true }));
  });

  it("/fitness lands on /health (AC2)", async () => {
    window.history.pushState({}, "", "/fitness");
    render(<App />);
    expect(await screen.findByLabelText("Get started")).toBeVisible();
    expect(window.location.pathname).toBe("/health");
  });

  it("/mental-health lands on /focus, which renders the Mental page unchanged (AC1, AC2)", async () => {
    window.history.pushState({}, "", "/mental-health");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "Focus blocks" }),
    ).toBeVisible();
    expect(window.location.pathname).toBe("/focus");
  });

  it("keeps the query on the way (?profile=, ?date= survive the redirect)", async () => {
    window.history.pushState({}, "", "/fitness?date=2026-11-30#top");
    render(<App />);
    expect(await screen.findByLabelText("Get started")).toBeVisible();
    expect(window.location.pathname).toBe("/health");
    expect(window.location.search).toContain("date=2026-11-30");
    expect(window.location.hash).toBe("#top");
  });
});
