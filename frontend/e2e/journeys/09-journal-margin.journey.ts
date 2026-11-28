import { expect, test } from "@playwright/test";

// S10 (#549): prompts above the empty editor, a tapped prompt writes an asked
// line, a written line earns a done note in the margin, and Undo marks it undone.
// The read is a real Assistant turn, so allow up to ~3 minutes for it.
test.setTimeout(6 * 60_000);

test("the journal shows prompts, takes an asked line, and the margin notes and undoes what Jarvis did", async ({
  page,
}) => {
  // Unique per run: the shared staging account keeps notes from earlier runs.
  const runToken = Math.random().toString(36).slice(2, 8);
  const line = `Ran 5k before lunch (e2e ${runToken}).`;

  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };

  // The day the journal page itself opens on: read it off the entry request
  // the page makes, so the spec and the app can never disagree about "today".
  const entryRequest = page.waitForRequest(
    (request) =>
      request.method() === "GET" &&
      /\/api\/journal\/\d{4}-\d{2}-\d{2}$/.test(
        new URL(request.url()).pathname,
      ),
  );
  await page.goto("/journal");
  const today = new URL((await entryRequest).url()).pathname.split("/").pop()!;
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
    await page.reload();
    const editor = page.getByPlaceholder("Start writing…");
    await expect(editor).toBeVisible();

    // Prompts sit above the empty editor, but only on a day the coach has
    // something to ask: the shared test account often has none, and the day's
    // digest is built once, so a journey cannot seed one reliably. When the API
    // lists prompts the page must show them and a tap must write an asked line;
    // otherwise the unit tests and Verify's exploration cover AC1/AC2.
    const promptsRes = await page.request.get(
      `/api/coaching/digest/prompts?date=${today}`,
      { headers },
    );
    const pending = promptsRes.ok()
      ? ((await promptsRes.json()) as { prompts: unknown[] }).prompts
      : [];
    if (pending.length > 0) {
      const prompts = page.getByRole("list", { name: "Jarvis asks" });
      await expect(prompts).toBeVisible();
      await prompts
        .getByRole("button", { name: /^Answer: / })
        .first()
        .click();
      // Tapping one writes a marked "Jarvis asked" line into the entry.
      await expect(page.locator('[data-asked="true"]').first()).toBeVisible();
    } else {
      test.info().annotations.push({
        type: "skip-part",
        description: "No journal prompts on the test account today",
      });
    }

    // Write a done thing beneath it, and wait for a read to note it.
    await editor.click();
    await page.keyboard.press("Control+End");
    await page.keyboard.type(`\n${line}`);

    // Wait for the read to note this exact line (not whichever note is first).
    // The margin shows no ids, so the API names the note and its label.
    type Note = {
      id: string;
      source_line: string;
      state: string;
      label: string;
    };
    const notesUrl = `${entryUrl}/notes`;
    const readNotes = async (): Promise<Note[]> => {
      const res = await page.request.get(notesUrl, { headers });
      return res.ok() ? ((await res.json()) as { notes: Note[] }).notes : [];
    };
    let mine: Note | undefined;
    await expect
      .poll(
        async () => {
          mine = (await readNotes()).find((n) => n.source_line.trim() === line);
          return mine?.state ?? "";
        },
        { timeout: 3 * 60_000, intervals: [5_000] },
      )
      .toBe("done");

    // Wide pages show the margin as a column; narrow ones fold it into one
    // line ("N things from this entry") that opens the same notes.
    const margin = page.getByRole("region", { name: "Journal margin" });
    const fold = page.getByRole("button", { name: /things? from this entry/ });
    await expect(margin.or(fold).first()).toBeVisible({ timeout: 60_000 });
    const openFold = async () => {
      if (
        (await fold.count()) > 0 &&
        (await fold.getAttribute("aria-expanded")) !== "true"
      ) {
        await fold.click();
      }
    };
    await openFold();
    const noteLabelled = (label: string) =>
      margin
        .getByTestId("journal-note")
        .filter({ has: page.getByText(label, { exact: true }) });
    const note = noteLabelled(mine!.label);
    // The margin polls the same notes; allow it a few refresh cycles.
    await expect(note).toBeVisible({ timeout: 60_000 });
    await expect(note).toHaveAttribute("data-state", "done");

    // Undo shows the same note as undone (its label may fall back once the
    // record is gone, so re-read it by id).
    await note.getByRole("button", { name: /^Undo:/ }).click();
    await expect
      .poll(
        async () => (await readNotes()).find((n) => n.id === mine!.id)?.state,
      )
      .toBe("undone");
    const undone = noteLabelled(
      (await readNotes()).find((n) => n.id === mine!.id)!.label,
    );
    await expect(undone).toHaveAttribute("data-state", "undone");
    await expect(undone.getByText("Undone")).toBeVisible();
  } finally {
    // Put the entry back as it was found.
    await page.request.put(entryUrl, {
      headers,
      data: { text: originalText },
    });
  }
});
