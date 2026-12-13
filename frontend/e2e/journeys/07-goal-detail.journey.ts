import { expect, test } from "@playwright/test";

test("a goal opens in place on the Goals page, and Delete is immediate with an Undo", async ({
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
    // Progress notes are written only by the Assistant now (#578 removed the
    // REST create route), so this journey proves the page itself: the row
    // opens the goal in place, and Delete is immediate with an Undo (#576).
    await page.goto("/goals");
    const list = page.getByRole("navigation", { name: "Goals" });
    await list.getByTestId(`goal-row-${goalId}`).click();
    await expect(page).toHaveURL(new RegExp(`goal=${goalId}$`));
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByRole("region", { name })).toBeVisible();
    await expect(page.getByTestId("goal-workspace-header")).toContainText(name);

    // Another goal opens in the same place, then this one again.
    await list.getByTestId(`goal-row-${otherId}`).click();
    await expect(page.getByTestId("goal-workspace-header")).toContainText(
      `${name} other`,
    );
    await list.getByTestId(`goal-row-${goalId}`).click();

    // Delete asks nothing; the toast's Undo brings the goal back.
    await page
      .getByTestId("goal-workspace-header")
      .getByRole("button", { name: "Delete" })
      .click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const toast = page
      .getByRole("status")
      .filter({ hasText: `Deleted ${name}.` });
    await expect(toast).toBeVisible();
    await expect(list.getByTestId(`goal-row-${goalId}`)).toHaveCount(0);
    await toast.getByRole("button", { name: "Undo" }).click();
    await expect(list.getByTestId(`goal-row-${goalId}`)).toBeVisible();
  } finally {
    // Always remove the seeded goal, even when an assertion failed.
    await page.request.delete(`/api/goals/${otherId}`, { headers });
    await page.request.delete(`/api/goals/${goalId}`, { headers });
  }
});
