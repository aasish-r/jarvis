import { expect, test } from "@playwright/test";
import { requireCredentials } from "../support";

// These journeys start signed out, so they ignore the shared auth state.
test.use({ storageState: { cookies: [], origins: [] } });

test("a registered user signs in through the form and reaches Today", async ({
  page,
}) => {
  const { email, password } = requireCredentials();
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);

  await page.getByPlaceholder("Email").fill(email);
  await page.getByPlaceholder("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/$/);
  await expect(
    page.getByRole("heading", { name: /^Today · \w+ \d{1,2} \w+$/ }),
  ).toBeVisible();
});

test("a wrong password is rejected with a message and stays on the form", async ({
  page,
}) => {
  const { email } = requireCredentials();
  await page.goto("/login");
  await page.getByPlaceholder("Email").fill(email);
  await page.getByPlaceholder("Password").fill("definitely-not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByText("Invalid email or password")).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
});
