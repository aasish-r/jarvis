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

  // The app asks for confirmation in a second dialog.
  const confirm = page.getByRole("dialog", {
    name: "Delete task",
    exact: true,
  });
  await confirm.getByRole("button", { name: "Delete", exact: true }).click();

  await expect(page.getByText(title)).toHaveCount(0);
});
