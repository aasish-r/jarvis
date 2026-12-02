import { expect, test } from "@playwright/test";
import { watchErrors } from "../support";

// Every authenticated route in frontend/src/App.tsx (the dev-only
// /design-system route is excluded). /progress redirects to /goals, so it has
// no screen of its own (journey 11 covers the redirect).
const ROUTES = [
  "/",
  "/journal",
  "/goals",
  "/notes",
  "/tasks",
  "/money",
  "/planner",
  "/fitness",
  "/mental-health",
  "/health",
  "/health/access",
  "/health/visit-brief",
  "/settings",
];

for (const path of ROUTES) {
  test(`${path} renders without errors`, async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto(path);

    await expect(page.getByRole("link", { name: "Settings" })).toBeVisible();
    await expect(page.getByRole("main")).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    // React Router's default error page and generic failure copy.
    await expect(page.getByText("Unexpected Application Error")).toHaveCount(0);
    await expect(page.getByText(/something went wrong/i)).toHaveCount(0);
    // Let in-flight data requests settle so late console errors are caught.
    await page.waitForLoadState("networkidle");
    expect(errors).toEqual([]);
  });
}

test("the top navigation moves between the main sections", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation").first();

  for (const [verb, url] of [
    ["Reflect", /\/journal$/],
    ["Health", /\/fitness$/],
    ["Planner", /\/tasks$/],
    ["Money", /\/money$/],
  ] as const) {
    await nav.getByRole("link", { name: verb }).click();
    await expect(page).toHaveURL(url);
  }

  await page.getByRole("link", { name: "Today" }).first().click();
  await expect(page).toHaveURL(/\/$/);
});
