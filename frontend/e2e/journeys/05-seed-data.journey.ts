import { expect, test } from "@playwright/test";
import { SEED } from "../support";

test("the seeded goal appears on Goals", async ({ page }) => {
  await page.goto("/goals");
  await expect(page.getByText(SEED.goal).first()).toBeVisible();
});

test("the seeded journal entry appears on Journal", async ({ page }) => {
  await page.goto("/journal");
  await expect(page.getByText(SEED.journal).first()).toBeVisible();
});
