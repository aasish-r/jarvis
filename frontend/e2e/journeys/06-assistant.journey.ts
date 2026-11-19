import { expect, test } from "@playwright/test";

test("the assistant answers a trivial message", async ({ page }) => {
  test.slow();
  await page.goto("/");

  const box = page.getByRole("textbox", { name: "Message Jarvis" });
  await box.fill("Reply with the single word: pong");
  await page.getByRole("button", { name: "Send" }).click();

  // The sent message is echoed, the input clears, and a reply renders.
  await expect(
    page.getByText("Reply with the single word: pong"),
  ).toBeVisible();
  await expect(box).toHaveValue("");
  // "pong" appears in the echoed message already; a reply makes it appear again.
  await expect
    .poll(() => page.getByText(/pong/i).count(), { timeout: 90_000 })
    .toBeGreaterThan(1);
});
