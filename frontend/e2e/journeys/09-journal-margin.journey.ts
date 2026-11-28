import { expect, test } from "@playwright/test";

// S10 (#549): prompts above the empty editor, a tapped prompt writes an asked
// line, a written line earns a done note in the margin, and Undo marks it undone.
// The read is a real Assistant turn, so allow up to ~3 minutes for it.
test.setTimeout(6 * 60_000);

test("the journal shows prompts, takes an asked line, and the margin notes and undoes what Jarvis did", async ({
  page,
}) => {
  const line = "Ran 5k before lunch.";

  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };

  // Today's date as the app sees it (local calendar day).
  const today = await page.evaluate(() =>
    new Date().toLocaleDateString("en-CA"),
  );
  const entryUrl = `/api/journal/${today}`;

  // Start from an empty entry, remembering any existing text to restore it.
  const existing = await page.request.get(entryUrl, { headers });
  const originalText = existing.ok()
    ? (((await existing.json()) as { text?: string }).text ?? "")
    : "";
  if (originalText) {
    await page.request.put(entryUrl, { headers, data: { text: "" } });
  }

  try {
    await page.goto("/journal");
    const editor = page.getByPlaceholder("Start writing…");
    await expect(editor).toBeVisible();

    // Prompts sit above the empty editor.
    const prompts = page.getByRole("list", { name: "Jarvis asks" });
    await expect(prompts).toBeVisible();
    await prompts
      .getByRole("button", { name: /^Answer: / })
      .first()
      .click();

    // Tapping one writes a marked "Jarvis asked" line into the entry.
    await expect(page.locator('[data-asked="true"]').first()).toBeVisible();

    // Write a done thing beneath it, and wait for a read to note it.
    await editor.click();
    await page.keyboard.press("Control+End");
    await page.keyboard.type(`\n${line}`);

    const margin = page.getByRole("region", { name: "Journal margin" });
    const note = margin.getByTestId("journal-note").first();
    await expect(note).toBeVisible({ timeout: 3 * 60_000 });
    await expect(note).toHaveAttribute("data-state", "done");

    // Undo shows the note as undone.
    await note.getByRole("button", { name: /^Undo:/ }).click();
    await expect(note).toHaveAttribute("data-state", "undone");
    await expect(note.getByText("Undone")).toBeVisible();
  } finally {
    // Put the entry back as it was found.
    await page.request.put(entryUrl, {
      headers,
      data: { text: originalText },
    });
  }
});
