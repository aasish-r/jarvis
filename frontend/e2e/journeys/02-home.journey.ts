import { expect, test } from "@playwright/test";
import { watchErrors } from "../support";

test("Home opens on screen 1, Today, beside the conversation", async ({
  page,
}) => {
  const errors = watchErrors(page);
  await page.goto("/");

  await expect(
    page.getByRole("heading", { name: /^Today · \w+ \d{1,2} \w+$/ }),
  ).toBeVisible();
  // One plain list: no This week, Someday or Crossed off sections.
  await expect(page.getByText("This week", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Crossed off", { exact: true })).toHaveCount(0);
  await expect(
    page.getByRole("combobox", { name: "Add or find a task" }),
  ).toBeVisible();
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
