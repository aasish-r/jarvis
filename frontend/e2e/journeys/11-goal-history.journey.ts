import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

// The merged Goals page (#554): list on the left, the selected goal's Habits,
// History and Progress notes on the right. Every test seeds through the API
// with a unique name and removes what it made in a `finally` block.

type Headers = { Authorization: string };

/** The app keeps its bearer token in localStorage (auth.setup wrote it). */
async function authHeaders(page: Page): Promise<Headers> {
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  return { Authorization: `Bearer ${token}` };
}

function uniqueToken(): string {
  return `${String(Date.now()).slice(-7)}${Math.floor(Math.random() * 90 + 10)}`;
}

/** Local calendar date, as the app computes "today" (src/lib/dates.ts). */
function localIso(d: Date): string {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0"),
  ].join("-");
}

async function createGoal(
  request: APIRequestContext,
  headers: Headers,
  name: string,
  parentGoalId?: string,
): Promise<string> {
  const res = await request.post("/api/goals", {
    headers,
    data: {
      name,
      why: "E2E goal history",
      life_area: "personal",
      ...(parentGoalId ? { parent_goal_id: parentGoalId } : {}),
    },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).id as string;
}

async function createTask(
  request: APIRequestContext,
  headers: Headers,
  data: Record<string, unknown>,
): Promise<string> {
  const res = await request.post("/api/tasks", { headers, data });
  expect(res.ok(), await res.text()).toBeTruthy();
  return (await res.json()).id as string;
}

/** A weekly quota habit linked to a goal, logged once today. */
async function seedLoggedHabit(
  request: APIRequestContext,
  headers: Headers,
  title: string,
  goalId: string,
): Promise<string> {
  const res = await request.post("/api/tasks", {
    headers,
    data: {
      title,
      goal_id: goalId,
      repeat: {
        cadence: "quota",
        period: "week",
        target_count: 3,
        freq: "weekly",
      },
    },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  const seriesId = (await res.json()).series_id as string;
  expect(seriesId).toBeTruthy();
  const log = await request.post(`/api/tasks/series/${seriesId}/log`, {
    headers,
    data: {},
  });
  expect(log.ok(), await log.text()).toBeTruthy();
  return seriesId;
}

async function cleanup(
  request: APIRequestContext,
  headers: Headers,
  { goalIds = [], taskIds = [] }: { goalIds?: string[]; taskIds?: string[] },
) {
  for (const id of taskIds) {
    await request.delete(`/api/tasks/${id}`, { headers });
  }
  // Children before their parent.
  for (const id of [...goalIds].reverse()) {
    await request.delete(`/api/goals/${id}`, { headers });
  }
}

test("S1: desktop /goals shows the list left and the first active goal's detail right", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const headers = await authHeaders(page);
  const name = `E2E goals layout ${uniqueToken()}`;
  const goalId = await createGoal(page.request, headers, name);
  try {
    const goals = (await (
      await page.request.get("/api/goals", { headers })
    ).json()) as {
      id: string;
      name: string;
      status: string;
      parent_goal_id: string | null;
    }[];
    const first = goals.find((g) => g.status === "active" && !g.parent_goal_id);
    expect(first).toBeTruthy();

    await page.goto("/goals");
    const list = page.getByRole("navigation", { name: "Goals" });
    await expect(list).toBeVisible();
    await expect(list.getByTestId(`goal-row-${goalId}`)).toBeVisible();

    // The first active goal is selected, and its detail is on the right.
    await expect(list.getByTestId(`goal-row-${first!.id}`)).toHaveAttribute(
      "aria-current",
      "true",
    );
    const detail = page.getByRole("region", { name: first!.name }).first();
    await expect(detail.getByText("Habits", { exact: true })).toBeVisible();
    await expect(detail.getByText("History", { exact: true })).toBeVisible();
    await expect(
      detail.getByText("Progress notes", { exact: true }),
    ).toBeVisible();

    const listBox = await list.boundingBox();
    const detailBox = await detail.boundingBox();
    expect(listBox!.x + listBox!.width).toBeLessThanOrEqual(detailBox!.x + 1);
  } finally {
    await cleanup(page.request, headers, { goalIds: [goalId] });
  }
});

test("S2: selecting a sub-goal scopes the right side and links back to the parent", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const headers = await authHeaders(page);
  const token = uniqueToken();
  const parentName = `E2E parent ${token}`;
  const childName = `E2E child ${token}`;
  const parentId = await createGoal(page.request, headers, parentName);
  const childId = await createGoal(page.request, headers, childName, parentId);
  try {
    await page.goto(`/goals?goal=${parentId}`);
    const list = page.getByRole("navigation", { name: "Goals" });
    await expect(list.getByTestId(`goal-row-${parentId}`)).toHaveAttribute(
      "aria-current",
      "true",
    );

    await list.getByTestId(`goal-row-${childId}`).click();
    await expect(page).toHaveURL(new RegExp(`goal=${childId}$`));
    await expect(list.getByTestId(`goal-row-${childId}`)).toHaveAttribute(
      "aria-current",
      "true",
    );
    const detail = page.getByRole("region", { name: childName });
    await expect(detail).toBeVisible();
    await expect(detail.getByText("Habits", { exact: true })).toBeVisible();
    await expect(detail.getByText("History", { exact: true })).toBeVisible();
    await expect(
      detail.getByText("Progress notes", { exact: true }),
    ).toBeVisible();

    // The header links back to the parent.
    const back = page.getByTestId("goal-parent-link");
    await expect(back).toHaveText(`‹ ${parentName}`);
    await back.click();
    await expect(list.getByTestId(`goal-row-${parentId}`)).toHaveAttribute(
      "aria-current",
      "true",
    );
    await expect(page.getByRole("region", { name: parentName })).toBeVisible();
  } finally {
    await cleanup(page.request, headers, { goalIds: [parentId, childId] });
  }
});

test("S5: a day lists what was done with its kind and sub-goal; an empty day says so", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const headers = await authHeaders(page);
  const token = uniqueToken();
  const parentId = await createGoal(
    page.request,
    headers,
    `E2E day parent ${token}`,
  );
  const childName = `E2E day child ${token}`;
  const childId = await createGoal(page.request, headers, childName, parentId);
  const habitTitle = `E2E habit ${token}`;
  const taskTitle = `E2E task ${token}`;
  const taskIds: string[] = [];
  try {
    await seedLoggedHabit(page.request, headers, habitTitle, childId);
    const taskId = await createTask(page.request, headers, {
      title: taskTitle,
      goal_id: childId,
    });
    taskIds.push(taskId);
    const done = await page.request.post(`/api/tasks/${taskId}/complete`, {
      headers,
    });
    expect(done.ok()).toBeTruthy();

    await page.goto(`/goals?goal=${parentId}`);
    const today = localIso(new Date());
    const todayCell = page.getByTestId(`goal-history-day-${today}`);
    await expect(todayCell).toHaveAttribute("data-filled", "true");
    await expect(todayCell).toHaveAttribute("aria-current", "date");
    await todayCell.click();

    const panel = page.getByTestId("goal-history-day-panel");
    await expect(panel.getByText("Done", { exact: true })).toBeVisible();
    const habitRow = panel
      .getByRole("listitem")
      .filter({ hasText: habitTitle });
    await expect(habitRow).toContainText(`Habit · ${childName}`);
    const taskRow = panel.getByRole("listitem").filter({ hasText: taskTitle });
    await expect(taskRow).toContainText(`Task · ${childName}`);

    // A day with nothing done: the middle of last month (nothing is seeded there).
    await page.getByRole("button", { name: "Previous month" }).click();
    const now = new Date();
    const lastMonth = new Date(now.getFullYear(), now.getMonth() - 1, 15);
    const emptyCell = page.getByTestId(
      `goal-history-day-${localIso(lastMonth)}`,
    );
    await expect(emptyCell).toHaveAttribute("data-filled", "false");
    await emptyCell.click();
    await expect(panel).toContainText(
      "Nothing done for this goal on this day.",
    );
    await expect(panel.getByRole("listitem")).toHaveCount(0);
  } finally {
    await cleanup(page.request, headers, {
      goalIds: [parentId, childId],
      taskIds,
    });
  }
});

test("S7: /progress lands on /goals and the navigation has no Progress", async ({
  page,
}) => {
  await page.goto("/progress");
  await expect(page).toHaveURL(/\/goals$/);
  await expect(page.getByRole("navigation", { name: "Goals" })).toBeVisible();

  await page.setViewportSize({ width: 1280, height: 900 });
  const nav = page.getByRole("navigation").first();
  await expect(nav).toBeVisible();
  await expect(page.getByRole("link", { name: "Progress" })).toHaveCount(0);
  // Open the Planner menu: Goals is there, Progress is not.
  await nav.getByRole("link", { name: "Planner" }).hover();
  await expect(
    page.getByRole("link", { name: "Goals", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Progress" })).toHaveCount(0);
});

test("S10: a task completed in the app shows on Goals without a reload", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const headers = await authHeaders(page);
  const token = uniqueToken();
  const goalName = `E2E live goal ${token}`;
  const goalId = await createGoal(page.request, headers, goalName);
  const taskTitle = `E2E live task ${token}`;
  const today = localIso(new Date());
  const taskIds: string[] = [];
  try {
    taskIds.push(
      await createTask(page.request, headers, {
        title: taskTitle,
        goal_id: goalId,
        scheduled_date: today,
      }),
    );

    // Open the goal first, so its history is already in the page's cache.
    await page.goto(`/goals?goal=${goalId}`);
    const todayCell = page.getByTestId(`goal-history-day-${today}`);
    await expect(todayCell).toHaveAttribute("data-filled", "false");

    // Move on inside the app (no reload) and tick the task on the week board.
    const nav = page.getByRole("navigation").first();
    await nav.getByRole("link", { name: "Planner" }).click();
    await expect(page).toHaveURL(/\/tasks$/);
    const card = page
      .getByRole("button", { name: new RegExp(taskTitle) })
      .first();
    await expect(card).toBeVisible();
    await card.getByRole("button").first().click();
    await expect(card).toContainText(taskTitle);

    // Back to Goals through the Planner menu, still without a reload.
    await nav.getByRole("link", { name: "Planner" }).hover();
    await page.getByRole("link", { name: "Goals", exact: true }).click();
    await page.getByTestId(`goal-row-${goalId}`).click();
    await expect(page).toHaveURL(new RegExp(`goal=${goalId}$`));

    const cell = page.getByTestId(`goal-history-day-${today}`);
    await expect(cell).toHaveAttribute("data-filled", "true");
    await cell.click();
    await expect(
      page
        .getByTestId("goal-history-day-panel")
        .getByRole("listitem")
        .filter({ hasText: taskTitle }),
    ).toContainText("Task");
  } finally {
    await cleanup(page.request, headers, { goalIds: [goalId], taskIds });
  }
});
