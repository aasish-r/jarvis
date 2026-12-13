import { expect, test, type Page } from "@playwright/test";

// The Focus coaching page (#557). Scenarios S1, S3, S5, S6, S12 (empty), S16,
// S18. Written against accessible names; focus blocks are seeded through the
// planner API and cancelled again in a finally block.

// One worker, in order (not "serial": a failure does not skip the rest). S16's
// running block counts toward the week's focused time, so run beside S18 it
// moved S18's figure mid-question (the config is fullyParallel).
test.describe.configure({ mode: "default" });

type Headers = { Authorization: string };

async function authHeaders(page: Page): Promise<Headers> {
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  return { Authorization: `Bearer ${token}` };
}

function main(page: Page) {
  return page.getByRole("main");
}

// The page opens on Day; the figures, charts and Week journeys below read Week.
async function openFocus(page: Page, view = "week") {
  await page.goto(`/focus?period=${view}`);
  await expect(
    page.getByRole("heading", { name: "Focus", exact: true, level: 1 }),
  ).toBeVisible();
  await page.waitForLoadState("networkidle");
}

test("S1: /focus is titled Focus, has no Focus habits, and a Day/Week/Month switch with arrows", async ({
  page,
}) => {
  await openFocus(page);
  await expect(page.getByRole("heading", { name: "Mental" })).toHaveCount(0);
  await expect(page.getByText(/Focus habits/i)).toHaveCount(0);

  await expect(
    page.getByRole("button", { name: "Day", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Week", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Month", exact: true }),
  ).toBeVisible();
  const prev = page.getByRole("button", { name: /previous|‹/i }).first();
  const next = page.getByRole("button", { name: /next|›/i }).first();
  await expect(prev).toBeVisible();
  await expect(next).toBeVisible();

  // Move a week back and forth: the period shown changes, then returns. (The
  // week already loaded comes back from the cache, so count the URL, not
  // requests.)
  const startParam = () => new URL(page.url()).searchParams.get("start");
  // This week: nothing ahead yet.
  await expect(next).toBeDisabled();
  await prev.click();
  await expect(next).toBeEnabled();
  const lastWeek = startParam();
  expect(lastWeek).not.toBeNull();
  await expect(
    page.getByRole("heading", { name: "Focus", exact: true, level: 1 }),
  ).toBeVisible();
  await next.click();
  await expect(next).toBeDisabled();
  await expect.poll(startParam).not.toBe(lastWeek);
  await expect(
    page.getByRole("heading", { name: "Focus", exact: true, level: 1 }),
  ).toBeVisible();

  // Month moves by a month and still shows the page.
  await page.getByRole("button", { name: "Month", exact: true }).click();
  await page.waitForLoadState("networkidle");
  await expect(
    page.getByRole("heading", { name: "Focus", exact: true, level: 1 }),
  ).toBeVisible();
});

test("S3: five figures, each with a change line; follow-through never says undefined", async ({
  page,
}) => {
  await openFocus(page);
  for (const name of [
    "Focused time",
    "Days on target",
    "Opens during focus",
    "Follow-through",
    "Check-in focus",
  ]) {
    await expect(
      main(page).getByText(name, { exact: true }).first(),
    ).toBeVisible();
  }
  await expect(main(page)).not.toContainText("undefined");
  await expect(main(page)).not.toContainText("NaN");
  // Follow-through reads as done and dropped counts.
  await expect(
    main(page)
      .getByText(/\d+\s*done/i)
      .first(),
  ).toBeVisible();
  await expect(
    main(page)
      .getByText(/\d+\s*dropped/i)
      .first(),
  ).toBeVisible();
  // Every figure carries a change against the previous period.
  await expect(
    main(page)
      .getByText(/vs\.?|last (week|month)|previous|no change|same/i)
      .first(),
  ).toBeVisible();
});

test("S5: the three trend charts are present and a bar shows its exact value on hover", async ({
  page,
}) => {
  await openFocus(page);
  const names = [
    "Focused time",
    "Distraction during focus",
    "Where your time went",
  ];
  for (const name of names) {
    await expect(
      main(page).getByRole("heading", { name, exact: true }).first(),
    ).toBeVisible();
  }

  const chart = main(page)
    .getByRole("region", { name: "Focused time" })
    .first();
  await expect(chart).toBeVisible();
  const bar = chart.locator("[role='img'], svg rect, [data-day]").first();
  if (await bar.isVisible().catch(() => false)) {
    await bar.hover();
    await expect(
      page
        .getByRole("tooltip")
        .or(chart.getByText(/\d+\s*(min|m\b|h\b)/i))
        .first(),
    ).toBeVisible();
  }
});

test("S6: Where your time went never calls the time distraction", async ({
  page,
}) => {
  await openFocus(page);
  const outside = main(page).getByRole("region", {
    name: "Where your time went",
  });
  await expect(outside).toBeVisible();
  await expect(outside).not.toContainText(/distract/i);
});

test("S12: Why you opened them during focus shows a quiet empty state on a fresh account", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const res = await page.request.get("/api/mental/focus-week", { headers });
  expect(res.ok(), await res.text()).toBeTruthy();
  const week = (await res.json()) as {
    why: { answer_count: number; min_answers: number };
  };
  test.skip(
    week.why.answer_count >= week.why.min_answers,
    "the account already has enough pause answers; run on a fresh account",
  );

  await openFocus(page);
  const why = main(page).getByRole("region", {
    name: "Why you opened them during focus",
  });
  await expect(why).toBeVisible();
  // Quiet: no themes, no idea buttons.
  await expect(why.getByRole("button")).toHaveCount(0);
});

test("S16: the Day view lists the seeded focus block with its time and title", async ({
  page,
}) => {
  const headers = await authHeaders(page);
  const title = `E2E focus block ${Date.now()}`;
  const start = new Date(Date.now() - 20 * 60_000);
  const end = new Date(Date.now() + 20 * 60_000);
  const created = await page.request.post("/api/planner/slots", {
    headers,
    data: {
      title,
      block_type: "focus",
      starts_at: start.toISOString(),
      ends_at: end.toISOString(),
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const { id } = (await created.json()) as { id: string };

  try {
    await openFocus(page, "day");
    const day = main(page).getByRole("region", { name: "Plan and worked" });
    await expect(day).toBeVisible();
    // Exact: the timeline's tooltip also names the block, with its time.
    await expect(day.getByText(title, { exact: true })).toBeVisible();
    // This block's own row shows its time range. Scoped to the row: blocks
    // earlier runs cancelled (shown as dropped) also carry times.
    const row = day.getByRole("listitem").filter({ hasText: title });
    await expect(
      row
        .getByText(/^\d{1,2}[:.]\d{2}–(\d{1,2}[:.]\d{2})?$/)
        .or(row.getByText(/^\d{1,2}[:.]\d{2}–\d{1,2}[:.]\d{2}$/)),
    ).toBeVisible();
    // A block that is running is a marker: no Finish in the page body.
    await expect(
      main(page).getByRole("button", { name: /finish/i }),
    ).toHaveCount(0);
  } finally {
    await page.request.delete(`/api/planner/slots/${id}`, { headers });
  }
});

/** The ways a reply may state a number of minutes: "125 minutes", "2h 5m", "2 hours and 5 minutes". */
function spoken(minutes: number): RegExp {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  const min = String.raw`\s*(?:m\b|mins?\b|minutes?\b)`;
  const hr = String.raw`\s*(?:h\b|hrs?\b|hours?\b)`;
  const forms = [String.raw`\b${minutes}${min}`];
  if (h > 0) {
    forms.push(
      m === 0
        ? String.raw`\b${h}${hr}`
        : String.raw`\b${h}${hr}[\s,]*(?:and\s+)?${m}${min}`,
    );
  }
  return new RegExp(forms.join("|"), "i");
}

test("S18: asking how focus went this week answers with the Focus page's figure", async ({
  page,
}) => {
  test.slow();
  const headers = await authHeaders(page);
  // This Monday in the browser's local date.
  const monday = await page.evaluate(() => {
    const d = new Date();
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  });
  const focused = async (): Promise<number> => {
    const res = await page.request.get(
      `/api/mental/focus-week?start=${monday}&period=week`,
      { headers },
    );
    expect(res.ok(), await res.text()).toBeTruthy();
    const week = (await res.json()) as {
      figures: { focused_minutes: { value: number } };
    };
    return Math.round(week.figures.focused_minutes.value);
  };
  // The shared account may already hold focus this week: measure from it.
  const before = await focused();

  const now = Date.now();
  const created = await page.request.post("/api/planner/slots", {
    headers,
    data: {
      title: `E2E S18 focus ${now}`,
      block_type: "focus",
      starts_at: new Date(now - 120 * 60_000).toISOString(),
      ends_at: new Date(now - 75 * 60_000).toISOString(),
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const { id } = (await created.json()) as { id: string };

  try {
    const total = await focused();
    expect(total - before).toBe(45);
    const figure = spoken(total);

    await page.goto("/");
    await page.waitForLoadState("networkidle");
    const question = "How was my focus this week?";
    const box = page.getByRole("textbox", { name: "Message Jarvis" });
    await box.fill(question);
    await expect(box).toHaveValue(question);
    await page.getByRole("button", { name: "Send" }).click();
    await expect(
      page.getByText(question, { exact: true }).last(),
    ).toBeVisible();

    // Read the reply the turn persisted, not the stream: before ce20f865 the
    // answer streamed in with its figure and was then retracted and replaced
    // by "Nothing was saved", so only the turn's final reply proves AC18.
    const reply = async (): Promise<string> => {
      const res = await page.request.get("/api/conversation", { headers });
      if (!res.ok()) return "";
      const { messages } = (await res.json()) as {
        messages: { role: string; content: string }[];
      };
      const asked = messages.map((m) => m.content).lastIndexOf(question);
      if (asked < 0) return "";
      const answer = messages
        .slice(asked + 1)
        .find((m) => m.role === "assistant");
      return answer?.content ?? "";
    };
    await expect
      .poll(reply, { timeout: 90_000, intervals: [2_000] })
      .toMatch(figure);
    expect(await reply()).not.toMatch(/Nothing was saved/);
    // The Pane's transcript shows that same answer.
    await expect(
      page.getByTestId("conversation-transcript").getByText(figure).first(),
    ).toBeVisible();
  } finally {
    await page.request.delete(`/api/planner/slots/${id}`, { headers });
  }
});
