import { expect, test, type Page } from "@playwright/test";
import { startFromEmptyConversation } from "../support";

test.beforeEach(startFromEmptyConversation);

// The one Health page (#555). Scenarios S1, S2, S3, S7, S10, S11, S12 and S18.
// Written against accessible names; data is read and seeded through the API.

type Headers = { Authorization: string };

type PageData = {
  day_one: boolean;
  cards: { key: string; title: string; pinned: boolean }[];
  hidden: { key: string; title: string }[];
  prompts: { text: string }[];
};

async function authHeaders(page: Page): Promise<Headers> {
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  return { Authorization: `Bearer ${token}` };
}

async function healthPageData(page: Page, headers: Headers) {
  const res = await page.request.get("/api/health/page", { headers });
  expect(res.ok(), await res.text()).toBeTruthy();
  return (await res.json()) as PageData;
}

async function placeCard(
  page: Page,
  headers: Headers,
  key: string,
  data: { pinned?: boolean; hidden?: boolean },
) {
  const res = await page.request.put(`/api/health/page/cards/${key}`, {
    headers,
    data,
  });
  expect(res.ok(), await res.text()).toBeTruthy();
}

function composer(page: Page) {
  return page.getByRole("textbox", { name: "Message Jarvis" });
}

async function tell(page: Page, text: string) {
  // Wait for the page to settle so a late render can't clear the draft.
  await page.waitForLoadState("networkidle");
  await composer(page).fill(text);
  await expect(composer(page)).toHaveValue(text);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(text, { exact: true }).last()).toBeVisible();
}

test("S1: the nav has one Health entry, and Focus under Reflect shows the Focus page", async ({
  page,
}) => {
  await page.goto("/");
  const nav = page.getByRole("navigation").first();

  await expect(
    nav.getByRole("link", { name: "Health", exact: true }),
  ).toHaveCount(1);
  for (const old of ["Physical", "Mental", "Wholistic Health View"]) {
    await expect(nav.getByRole("link", { name: old, exact: true })).toHaveCount(
      0,
    );
  }
  // Entries with a submenu (Planner) are buttons, the rest links: read both.
  const labels = await nav
    .locator(":scope > *")
    .evaluateAll((els) => els.map((el) => el.textContent ?? ""));
  const names = labels.map((l) => l.replace(/[▾\s]+$/u, "").trim());
  // Focus sits under Reflect, beside Journal: not an entry on the bar itself.
  expect(names).not.toContain("Focus");
  expect(names).toContain("Reflect");

  await nav.getByRole("link", { name: /^Reflect/ }).hover();
  await page.getByRole("link", { name: "Focus", exact: true }).click();
  await expect(page).toHaveURL(/\/focus$/);
  // #557 redesigned /focus as the Focus page (journey 14 covers it).
  await expect(
    page.getByRole("heading", { name: "Focus", exact: true, level: 1 }),
  ).toBeVisible();
});

test("S2: the old /fitness and /mental-health links land on /health and /focus", async ({
  page,
}) => {
  await page.goto("/fitness");
  await expect(page).toHaveURL(/\/health$/);
  await page.goto("/mental-health");
  await expect(page).toHaveURL(/\/focus$/);
});

test("S3: Health has no text box, Capture button or pending-meal card", async ({
  page,
}) => {
  await page.goto("/health");
  const main = page.getByRole("main");
  await expect(main).toBeVisible();
  await page.waitForLoadState("networkidle");

  await expect(main.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Capture" })).toHaveCount(0);
  await expect(page.getByText(/pending meal/i)).toHaveCount(0);
  // #581: the Health cards sit under one "Trends" heading (shown when there are
  // cards), below the Day card. Never more than one section heading of its kind.
  expect(
    await main.getByRole("heading", { name: "Trends" }).count(),
  ).toBeLessThanOrEqual(1);

  // One column: no two cards sit side by side.
  const cards = await main.getByRole("article").all();
  const lefts: number[] = [];
  for (const card of cards) {
    const box = await card.boundingBox();
    if (box) lefts.push(Math.round(box.x));
  }
  expect(new Set(lefts).size).toBeLessThanOrEqual(1);
});

test("S7: Archive moves a card to the Hidden line and Show restores it; the menu has no Move to top", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const before = await healthPageData(page, headers);
  // Start from nothing hidden: a run cut short elsewhere can leave cards hidden.
  for (const c of [...before.cards, ...before.hidden]) {
    await placeCard(page, headers, c.key, { pinned: false, hidden: false });
  }
  const data = await healthPageData(page, headers);
  test.skip(data.cards.length < 1, "needs at least one Health card");
  const other = data.cards[0];
  // Leave nothing hidden, not the state found: putting a leftover back kept a
  // stray hidden Weight card hidden for every later run, and S11's weigh-in
  // then landed on the Hidden line (13 Dec 2026).
  const keys = new Set([...data.cards, ...before.hidden].map((c) => c.key));

  try {
    await page.goto("/health");
    const card = page.getByLabel(other.title, { exact: true }).first();
    await card.getByRole("button", { name: `${other.title} options` }).click();
    await expect(
      page.getByRole("menuitem", { name: /Pin to top|Move to top/ }),
    ).toHaveCount(0);
    await page.getByRole("menuitem", { name: "Archive" }).click();

    // The archived card leaves the page and is named in "Hidden: … · Show".
    const hidden = page.getByText(/^Hidden:/);
    await expect(hidden).toContainText(other.title);
    await expect(page.getByLabel(other.title, { exact: true })).toHaveCount(0);

    await page.getByRole("button", { name: `Show ${other.title}` }).click();
    await expect(
      page.getByLabel(other.title, { exact: true }).first(),
    ).toBeVisible({ timeout: 15_000 });
  } finally {
    for (const key of keys) {
      await placeCard(page, headers, key, { pinned: false, hidden: false });
    }
  }
});

test("S10: an account with no health data sees only the day-one card", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const data = await healthPageData(page, headers);
  test.skip(
    !data.day_one,
    "the shared account already has health data; run on a fresh account",
  );
  await page.goto("/health");
  const main = page.getByRole("main");
  await expect(main.getByText(/Tell Jarvis/i).first()).toBeVisible();
  await expect(
    main.getByRole("link", { name: /Health Connect/i }),
  ).toBeVisible();
  await expect(page.getByText(/^Needs attention/)).toHaveCount(0);
  await expect(page.getByText(/^Hidden:/)).toHaveCount(0);
  await expect(main.getByRole("heading", { name: "Weight" })).toHaveCount(0);
});

test("S11: a first weigh-in told to Jarvis shows the Weight card without a reload", async ({
  page,
}) => {
  test.slow();
  const headers = await authHeaders(page);
  // A Weight card hidden earlier would take the weigh-in to the Hidden line.
  await placeCard(page, headers, "weight", { pinned: false, hidden: false });
  const before = await healthPageData(page, headers);
  // The shared account may hold a weigh-in a cut-short run left (only an Undo
  // removes one). Then the card is there already and must take the new figure
  // without a reload instead.
  const first = !before.cards.some((c) => c.key === "weight");
  const kg = (60 + Math.floor(Math.random() * 300) / 10).toFixed(1);

  try {
    await page.goto("/health");
    if (first) {
      await expect(page.getByLabel("Weight", { exact: true })).toHaveCount(0);
    }
    await tell(page, `I weighed ${kg} kg this morning`);

    const card = page.getByLabel("Weight", { exact: true }).first();
    await expect(card).toBeVisible({ timeout: 90_000 });
    await expect(card).toContainText(kg, { timeout: 90_000 });
  } finally {
    // Undo this weigh-in even when a step failed, so the next run starts
    // where this one did. The thread holds only this test's turn.
    const res = await page.request.get("/api/conversation", { headers });
    const thread = res.ok()
      ? ((await res.json()) as {
          messages: {
            actions: {
              id: string;
              capability_name: string;
              undoable: boolean;
            }[];
          }[];
        })
      : { messages: [] };
    for (const m of thread.messages) {
      for (const a of m.actions) {
        if (a.capability_name === "fitness.log_weight" && a.undoable) {
          await page.request.post(`/api/conversation/actions/${a.id}/undo`, {
            headers,
          });
        }
      }
    }
  }
});

test("S12: 'had oats for breakfast' logs to today and the reply names the day, then 'yesterday'", async ({
  page,
}) => {
  test.slow();
  await page.goto("/");

  await tell(page, "had oats for breakfast");
  await expect(
    page.getByText(/for today,? \w{3},? \w{3} \d{1,2}/i).last(),
  ).toBeVisible({
    timeout: 90_000,
  });
  await expect(page.getByRole("button", { name: "Undo" }).last()).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).last().click();

  await tell(page, "had oats for breakfast yesterday");
  await expect(
    page.getByText(/yesterday,? \w{3},? \w{3} \d{1,2}/i).last(),
  ).toBeVisible({
    timeout: 90_000,
  });
  await expect(page.getByRole("button", { name: "Undo" }).last()).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).last().click();
});

test("S18: on Health the composer placeholder changes and prompts fill it without sending", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const { prompts } = await healthPageData(page, headers);

  // Elsewhere the composer is unchanged.
  await page.goto("/journal");
  await expect(composer(page)).toHaveAttribute(
    "placeholder",
    "Message Jarvis…",
  );

  await page.goto("/health");
  await expect(composer(page)).toHaveAttribute(
    "placeholder",
    "Tell Jarvis what you ate, how you slept, or drop in a report…",
  );

  test.skip(prompts.length === 0, "no Health prompts for this account yet");
  expect(prompts.length).toBeGreaterThan(0);
  const shown = prompts.slice(0, 3);
  const first = page.getByRole("button", { name: shown[0].text, exact: true });
  await expect(first).toBeVisible();
  const threadBefore = await page.getByText(shown[0].text).count();
  const undoBefore = await page.getByRole("button", { name: "Undo" }).count();

  await first.click();
  await expect(composer(page)).toHaveValue(shown[0].text);
  // Nothing posted: the text is only in the chip and the composer.
  await expect(page.getByRole("button", { name: "Undo" })).toHaveCount(
    undoBefore,
  );
  // The composer now holds the text too (it counts as page text); the thread
  // gained nothing.
  expect(await page.getByText(shown[0].text).count()).toBeLessThanOrEqual(
    threadBefore + 1,
  );
});

// ---------------------------------------------------------------------------
// The Health day (#581): week strip, Day card, trend headlines.
// Dates come from the record's today (`GET /api/health/page/day`), never from
// the runner's clock. Meals are seeded through the API and removed in finally.

type DayRead = { date: string; today: string; week: { date: string }[] };

async function readDay(page: Page, headers: Headers, day?: string) {
  const res = await page.request.get(
    `/api/health/page/day${day ? `?day=${day}` : ""}`,
    { headers },
  );
  expect(res.ok(), await res.text()).toBeTruthy();
  return (await res.json()) as DayRead;
}

function shiftIso(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

const SHORT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const SHORT_MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

/** "Wed 9 Dec": the Day card's title. */
function dayTitle(iso: string): string {
  const d = new Date(`${iso}T12:00:00Z`);
  return `${SHORT_DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${SHORT_MONTHS[d.getUTCMonth()]}`;
}

/** The strip pill's accessible name starts with this ("Monday, December 14"). */
function pillName(iso: string): RegExp {
  const label = new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
  return new RegExp(`^${label}`);
}

function pill(page: Page, iso: string) {
  return page.getByRole("group", { name: "Week" }).getByRole("button", {
    name: pillName(iso),
  });
}

function dayCard(page: Page, iso: string) {
  return page.getByLabel(`Day ${dayTitle(iso)}`, { exact: true });
}

async function seedMeal(
  page: Page,
  headers: Headers,
  data: Record<string, unknown>,
): Promise<string> {
  const res = await page.request.post("/api/nutrition/logs", {
    headers,
    data,
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  const id = ((await res.json()) as { id: string }).id;
  // A created log starts as pending_review; the Day card lists confirmed meals
  // only (as the day's meals read does), so confirm it like a reviewed meal.
  const confirm = await page.request.patch(`/api/nutrition/logs/${id}`, {
    headers,
    data: { status: "confirmed" },
  });
  expect(confirm.ok(), await confirm.text()).toBeTruthy();
  return id;
}

async function removeLogs(page: Page, headers: Headers, ids: string[]) {
  for (const id of ids) {
    // Already gone when the test deleted it itself: a 404 is fine.
    await page.request.delete(`/api/nutrition/logs/${id}`, { headers });
  }
}

/** Each Health card's text (headline, sentence, footer), keyed by card title. */
async function cardTexts(page: Page): Promise<Record<string, string>> {
  const articles = await page.getByRole("main").getByRole("article").all();
  const out: Record<string, string> = {};
  for (const a of articles) {
    const title = (await a.getAttribute("aria-label")) ?? "";
    out[title] = ((await a.innerText()) ?? "").replace(/\s+/g, " ").trim();
  }
  return out;
}

test("H1: Health opens with the 7-day strip and a Day card, today picked, nothing to expand (AC1)", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const { today } = await readDay(page, headers);
  await page.goto("/health");

  const week = page.getByRole("group", { name: "Week" });
  await expect(week).toBeVisible();
  await expect(
    week.getByRole("button", { name: /^[A-Z][a-z]+day, / }),
  ).toHaveCount(7);
  await expect(pill(page, today)).toHaveAttribute("aria-pressed", "true");
  await expect(week.getByRole("button", { name: "Next week" })).toBeDisabled();
  await expect(week.getByRole("button", { name: "Today" })).toHaveCount(0);

  const card = dayCard(page, today);
  await expect(card).toBeVisible();
  await expect(card.getByRole("button", { expanded: false })).toHaveCount(0);
  // The strip sits under Needs attention when that section shows.
  const needs = page.getByText(/^Needs attention/);
  if (await needs.count()) {
    const needsBox = await needs.first().boundingBox();
    const weekBox = await week.boundingBox();
    expect(weekBox!.y).toBeGreaterThan(needsBox!.y);
  }
});

test("H2: picking a past day changes only the Day card; ‹ › and Today work; the address follows (AC2, AC3, AC10)", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const { today } = await readDay(page, headers);
  const past = shiftIso(today, -3);
  const name = `E2E strip meal ${Date.now()}`;
  const ids: string[] = [];

  try {
    ids.push(
      await seedMeal(page, headers, {
        date: past,
        meal_type: "snack",
        description: name,
        meal_name: name,
        total_kcal: 321,
        total_protein_g: 12,
      }),
    );
    await page.goto("/health");
    await expect(dayCard(page, today)).toBeVisible();
    await page.waitForLoadState("networkidle");
    const before = await cardTexts(page);
    expect(Object.keys(before).length).toBeGreaterThan(0);

    // Pick the past day: the Day card changes, the Health cards do not.
    await pill(page, past).click();
    await expect(pill(page, past)).toHaveAttribute("aria-pressed", "true");
    const card = dayCard(page, past);
    await expect(card).toBeVisible();
    await expect(card.getByText(name)).toBeVisible();
    await expect(card.getByText(/321 kcal/).first()).toBeVisible();
    await expect(dayCard(page, today)).toHaveCount(0);
    expect(await cardTexts(page)).toEqual(before);
    await expect(page).toHaveURL(new RegExp(`[?&]day=${past}`));

    // Today shows because another day is picked, and returns to today.
    const todayBtn = page.getByRole("button", { name: "Today", exact: true });
    await expect(todayBtn).toBeVisible();

    // ‹ moves the strip by a week; › is then available.
    await page.getByRole("button", { name: "Previous week" }).click();
    const earlier = shiftIso(past, -7);
    await expect(pill(page, earlier)).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("button", { name: "Next week" })).toBeEnabled();
    await expect(dayCard(page, earlier)).toBeVisible();

    // › moves forward a week again.
    await page.getByRole("button", { name: "Next week" }).click();
    await expect(pill(page, past)).toHaveAttribute("aria-pressed", "true");

    // A reload keeps the picked day (AC10).
    await page.reload();
    await expect(pill(page, past)).toHaveAttribute("aria-pressed", "true");
    await expect(dayCard(page, past).getByText(name)).toBeVisible();

    // Opening the address with a day picks that day.
    await page.goto(`/health?day=${past}`);
    await expect(pill(page, past)).toHaveAttribute("aria-pressed", "true");

    // Today returns to today; the address drops the day; › is unavailable.
    await page.getByRole("button", { name: "Today", exact: true }).click();
    await expect(pill(page, today)).toHaveAttribute("aria-pressed", "true");
    await expect(dayCard(page, today)).toBeVisible();
    await expect(page).not.toHaveURL(/[?&]day=/);
    await expect(
      page.getByRole("button", { name: "Next week" }),
    ).toBeDisabled();
    await expect(
      page.getByRole("button", { name: "Today", exact: true }),
    ).toHaveCount(0);
  } finally {
    await removeLogs(page, headers, ids);
  }
});

test("H3: the Health cards carry trend headlines, no Day ▾, no Earlier/Later, no Today line (AC6)", async ({
  page,
}) => {
  await page.goto("/health");
  const main = page.getByRole("main");
  await expect(main.getByRole("article").first()).toBeVisible();
  await page.waitForLoadState("networkidle");

  await expect(main.getByRole("button", { name: /Day ▾/ })).toHaveCount(0);
  await expect(main.getByText("Day ▾")).toHaveCount(0);
  await expect(
    main.getByRole("button", { name: /^(Earlier|Later)$/ }),
  ).toHaveCount(0);
  await expect(main.getByText(/^Today\b/)).toHaveCount(0);

  // Every card with a figure shows it beside its title, whatever day is picked.
  for (const title of ["Weight", "Food", "Sleep", "Steps & workouts"]) {
    const card = main.getByLabel(title, { exact: true });
    if ((await card.count()) === 0) continue;
    const text = ((await card.first().innerText()) ?? "").trim();
    expect(text.length, `${title} card has a headline`).toBeGreaterThan(
      title.length,
    );
  }
});

test("H4: clicking a trend chart opens it large; Weight offers 30 days / 90 days / 1 year (AC7)", async ({
  page,
}) => {
  await page.goto("/health");
  const main = page.getByRole("main");
  await expect(main.getByRole("article").first()).toBeVisible();
  const charts = main.getByRole("button", {
    name: /chart, .*Press Enter to open it large/,
  });
  test.skip((await charts.count()) === 0, "no card on the account has a chart");

  const weight = main.getByLabel("Weight", { exact: true });
  const weightChart = weight.getByRole("button", {
    name: /chart, .*Press Enter to open it large/,
  });
  const hasWeight = (await weightChart.count()) > 0;
  const target = hasWeight ? weightChart.first() : charts.first();
  await target.click();

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  if (hasWeight) {
    const range = dialog.getByRole("group", { name: "Range" });
    for (const label of ["30 days", "90 days", "1 year"]) {
      await range.getByRole("button", { name: label }).click();
      await expect(range.getByRole("button", { name: label })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    }
  }
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
});

test("H5: a meal deleted from the Day card goes; a skipped meal's Undo brings its slot back (AC9)", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const { today } = await readDay(page, headers);
  const past = shiftIso(today, -2);
  const name = `E2E delete meal ${Date.now()}`;
  const ids: string[] = [];

  try {
    ids.push(
      await seedMeal(page, headers, {
        date: past,
        meal_type: "snack",
        description: name,
        meal_name: name,
        total_kcal: 123,
      }),
    );
    // A skipped dinner on the same day, for the Undo. The shared account may
    // already hold a dinner (or a dinner skip) that day, and creating a skip is
    // idempotent: it would hand back someone else's row. Then only the delete
    // is covered, and nothing that was already there is touched.
    const existing = await page.request.get("/api/fitness/meals", {
      headers,
      params: { date: past },
    });
    expect(existing.ok(), await existing.text()).toBeTruthy();
    const { meals } = (await existing.json()) as {
      meals: { meal_type: string }[];
    };
    let skipped = false;
    if (!meals.some((meal) => meal.meal_type === "dinner")) {
      const skip = await page.request.post("/api/nutrition/skips", {
        headers,
        data: { date: past, meal_type: "dinner" },
      });
      if (skip.ok()) {
        ids.push(((await skip.json()) as { id: string }).id);
        skipped = true;
      }
    }

    await page.goto(`/health?day=${past}`);
    const card = dayCard(page, past);
    const row = card.getByRole("listitem").filter({ hasText: name });
    await expect(row).toBeVisible();

    await row.getByRole("button", { name: "Delete" }).click();
    await row.getByRole("button", { name: "Yes" }).click();
    await expect(card.getByText(name)).toHaveCount(0);
    // It is gone on the server too.
    await page.reload();
    await expect(dayCard(page, past)).toBeVisible();
    await expect(dayCard(page, past).getByText(name)).toHaveCount(0);

    if (skipped) {
      const skippedRow = dayCard(page, past)
        .getByRole("listitem")
        .filter({ hasText: /Dinner — skipped/ });
      await expect(skippedRow).toBeVisible();
      await skippedRow.getByRole("button", { name: "Undo skip" }).click();
      await expect(skippedRow).toHaveCount(0);
    }
  } finally {
    await removeLogs(page, headers, ids);
  }
});
