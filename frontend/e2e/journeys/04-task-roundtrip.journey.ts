import { expect, test } from "@playwright/test";

test("a task is added, seen on the week, and deleted", async ({ page }) => {
  // The title carries a unique token, so parallel runs never collide.
  const title = `E2E roundtrip ${String(Date.now()).slice(-7)}`;

  await page.goto("/tasks");
  await page.getByRole("button", { name: "+ Add" }).click();
  await page
    .getByRole("textbox", { name: /Type naturally/ })
    .fill(`${title} today`);
  await page.getByRole("button", { name: "Parse" }).click();
  await page.getByRole("button", { name: "Add & Schedule" }).click();

  // Created: it shows up on the week board.
  const card = page.getByRole("button", { name: new RegExp(title) }).first();
  await expect(card).toBeVisible();

  // Open it and delete it.
  await card.click();
  const detail = page.getByRole("dialog", { name: /^Task #/ });
  await expect(detail.getByRole("heading", { name: title })).toBeVisible();
  await detail.getByRole("button", { name: "Delete task" }).click();

  // No confirmation: the task goes at once, with an Undo toast.
  await expect(page.getByRole("button", { name: "Undo" })).toBeVisible();

  await expect(
    page.getByRole("button", { name: new RegExp(title) }),
  ).toHaveCount(0);
});
