import { expect, test } from "@playwright/test";

test("a goal's name opens its detail with progress, and Escape closes it", async ({
  page,
}) => {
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
    data: { name, why: "Prove the dialog works", life_area: "personal" },
  });
  expect(created.ok()).toBeTruthy();
  const goalId = (await created.json()).id as string;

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

    // AC1: tapping the goal's name opens a dialog titled with that name.
    await page.goto("/goals");
    const nameButton = page.getByRole("button", { name, exact: true });
    await nameButton.click();
    const dialog = page.getByRole("dialog", { name });
    await expect(dialog).toBeVisible();

    // AC2: every note is listed, newest first, with its mood marker.
    const newer = dialog.getByText("E2E newer note");
    const older = dialog.getByText("E2E older note");
    await expect(newer).toBeVisible();
    await expect(older).toBeVisible();
    const newerBox = await newer.boundingBox();
    const olderBox = await older.boundingBox();
    expect(newerBox!.y).toBeLessThan(olderBox!.y);
    await expect(
      dialog.getByRole("img", { name: "Mood 5 of 5" }),
    ).toBeVisible();
    await expect(
      dialog.getByRole("img", { name: "Mood 2 of 5" }),
    ).toBeVisible();

    // AC5: Escape closes it and focus returns to the goal name.
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name })).toHaveCount(0);
    await expect(nameButton).toBeFocused();

    // AC7: a note written outside this browser (no Effects reach the page)
    // shows when the dialog reopens, without reloading.
    const today = new Date().toISOString().slice(0, 10);
    const third = await page.request.post(`/api/goals/${goalId}/progress`, {
      headers,
      data: { date: today, sentiment: 4, note: "E2E reopen note" },
    });
    expect(third.ok()).toBeTruthy();
    await nameButton.click();
    await expect(
      page.getByRole("dialog", { name }).getByText("E2E reopen note"),
    ).toBeVisible();
  } finally {
    // Always remove the seeded goal, even when an assertion failed.
    await page.request.delete(`/api/goals/${goalId}`, { headers });
  }
});
