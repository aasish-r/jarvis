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
  await expect(main.getByRole("heading", { name: "Trends" })).toHaveCount(0);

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
