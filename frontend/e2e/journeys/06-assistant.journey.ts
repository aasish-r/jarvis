import { expect, test } from "@playwright/test";
import { startFromEmptyConversation } from "../support";

test.beforeEach(startFromEmptyConversation);

test("the assistant answers a trivial message", async ({ page }) => {
  test.slow();
  await page.goto("/");

  // The test account keeps its chat history between runs, so make this run's
  // message unique and look only for it.
  const word = `pong${Date.now().toString(36)}`;
  const message = `Reply with the single word: ${word}`;

  const box = page.getByRole("textbox", { name: "Message Jarvis" });
  await box.fill(message);
  await page.getByRole("button", { name: "Send" }).click();

  // The sent message is echoed, the input clears, and a reply renders.
  await expect(page.getByText(message, { exact: true })).toBeVisible();
  await expect(box).toHaveValue("");
  // The word appears once in the echoed message; the reply makes it appear again.
  await expect
    .poll(() => page.getByText(new RegExp(word, "i")).count(), {
      timeout: 90_000,
    })
    .toBeGreaterThan(1);
});
