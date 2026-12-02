import { expect, test } from "@playwright/test";

test("a goal opens on the Goals page with its progress notes, newest first, and a note added elsewhere appears without a reload", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  // The name carries a unique token, so parallel runs never collide.
  const name = `E2E goal detail ${String(Date.now()).slice(-7)}`;

  // The app keeps its bearer token in localStorage (auth.setup wrote it).
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };

  // Seed through the API: one goal with an older and a newer progress note.
  const created = await page.request.post("/api/goals", {
    headers,
    data: { name, why: "Prove the Goals page works", life_area: "personal" },
  });
  expect(created.ok()).toBeTruthy();
  const goalId = (await created.json()).id as string;
  const other = await page.request.post("/api/goals", {
    headers,
    data: { name: `${name} other`, life_area: "personal" },
  });
  expect(other.ok()).toBeTruthy();
  const otherId = (await other.json()).id as string;

  try {
    const notes = [
      { date: "2026-11-01", sentiment: 2, note: "E2E older note" },
      { date: "2026-11-15", sentiment: 5, note: "E2E newer note" },
    ];
    for (const data of notes) {
      const res = await page.request.post(`/api/goals/${goalId}/progress`, {
        headers,
        data,
      });
      expect(res.ok()).toBeTruthy();
    }

    // The goal's row in the list opens its detail in place (no dialog).
    await page.goto("/goals");
    const list = page.getByRole("navigation", { name: "Goals" });
    await list.getByTestId(`goal-row-${goalId}`).click();
    await expect(page).toHaveURL(new RegExp(`goal=${goalId}$`));
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const detail = page.getByRole("region", { name });
    await expect(detail).toBeVisible();
    await expect(page.getByTestId("goal-workspace-header")).toContainText(name);

    // Every note is in the Progress notes feed, newest first, with its mood.
    const feed = page.getByTestId("goal-progress-note");
    await expect(feed).toHaveCount(2);
    await expect(feed.nth(0)).toContainText("E2E newer note");
    await expect(feed.nth(0)).toContainText("5 of 5");
    await expect(feed.nth(1)).toContainText("E2E older note");
    await expect(feed.nth(1)).toContainText("2 of 5");

    // Notes never appear in the History day panel.
    await expect(page.getByTestId("goal-history-day-panel")).not.toContainText(
      "E2E newer note",
    );

    // A note written outside this browser (no Effects reach the page) shows
    // when the goal is opened again, without reloading.
    const today = new Date();
    const iso = [
      today.getFullYear(),
      String(today.getMonth() + 1).padStart(2, "0"),
      String(today.getDate()).padStart(2, "0"),
    ].join("-");
    const third = await page.request.post(`/api/goals/${goalId}/progress`, {
      headers,
      data: { date: iso, sentiment: 4, note: "E2E reopen note" },
    });
    expect(third.ok()).toBeTruthy();
    // Open another goal, then this one again: the sections refetch on mount.
    await list.getByTestId(`goal-row-${otherId}`).click();
    await list.getByTestId(`goal-row-${goalId}`).click();
    await expect(page.getByTestId("goal-progress-note").first()).toContainText(
      "E2E reopen note",
    );
  } finally {
    // Always remove the seeded goal, even when an assertion failed.
    await page.request.delete(`/api/goals/${otherId}`, { headers });
    await page.request.delete(`/api/goals/${goalId}`, { headers });
  }
});
