import { expect, test } from "@playwright/test";
import { watchErrors } from "../support";

// Every authenticated route (/fitness and /mental-health now redirect, see
// journey 13) in frontend/src/App.tsx (the dev-only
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
  "/health",
  "/focus",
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
    ["Health", /\/health$/],
    ["Planner", /\/tasks$/],
    ["Money", /\/money$/],
  ] as const) {
    await nav.getByRole("link", { name: verb }).click();
    await expect(page).toHaveURL(url);
  }

  // Focus sits under Reflect, beside Journal (#557), not on the bar itself.
  await expect(
    nav.getByRole("link", { name: "Focus", exact: true }),
  ).toHaveCount(0);
  await nav.getByRole("link", { name: /^Reflect/ }).hover();
  await page.getByRole("link", { name: "Focus", exact: true }).click();
  await expect(page).toHaveURL(/\/focus$/);

  // Keyboard only: open Reflect's menu with ArrowDown and reach Focus.
  await page.goto("/");
  const reflect = nav.getByRole("link", { name: /^Reflect/ });
  await expect(reflect).toHaveAttribute("aria-expanded", "false");
  await reflect.focus();
  await page.keyboard.press("ArrowDown");
  await expect(reflect).toHaveAttribute("aria-expanded", "true");
  const reflectPages = page.getByRole("group", { name: "Reflect" });
  await expect(
    reflectPages.getByRole("link", { name: "Journal" }),
  ).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(reflectPages.getByRole("link", { name: "Focus" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(reflect).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/focus$/);

  // One Health entry; the old labels are gone (#555).
  for (const old of ["Physical", "Mental", "Wholistic Health View"]) {
    await expect(nav.getByRole("link", { name: old, exact: true })).toHaveCount(
      0,
    );
  }

  await page.getByRole("link", { name: "Today" }).first().click();
  await expect(page).toHaveURL(/\/$/);
});
