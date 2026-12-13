import { expect, test } from "@playwright/test";
import { watchErrors } from "../support";

test("Today loads the board and the conversation", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/");

  await expect(
    page.getByRole("heading", { name: "Today’s board" }),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Today" })).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Message Jarvis" }),
  ).toBeVisible();
  // The top bar's first item is the Home icon, marked as the current page.
  await expect(page.getByRole("link", { name: "Home" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(errors).toEqual([]);
});
