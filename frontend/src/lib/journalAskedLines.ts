/**
 * The "Jarvis asked" line: how a Journal prompt lives inside plain entry text.
 *
 * Mirrors `backend/app/domains/journal/asked_lines.py` exactly (rules and
 * cases); `__tests__/lib/journalAskedLines.test.ts` pins the same cases as the
 * backend test. The entry stays plain text: the marker is the format.
 *
 * - An asked line is a line whose text, after leading whitespace, starts with
 *   `ASKED_PREFIX` (case-sensitive) and has a non-empty question after it.
 * - `formatAskedLine` folds the question onto one line.
 * - The answer to an asked line is the run of owner lines directly beneath it,
 *   up to the first blank line, the next asked line or the end.
 * - `appendAskedLine` adds the line at the end, after one blank line when the
 *   entry has text, and returns the cursor offset on the empty line beneath.
 */

export const ASKED_PREFIX = "Jarvis asked: ";

export interface AskedExchange {
  question: string;
  /** The owner's lines under the question, joined by "\n"; "" when unanswered. */
  answer: string;
}

export function formatAskedLine(question: string): string {
  const folded = question.replace(/\s+/g, " ").trim();
  if (!folded) {
    throw new Error("An asked line needs a question");
  }
  return `${ASKED_PREFIX}${folded}`;
}

/** The question an asked line carries, or `null` for an owner line. */
export function parseAskedLine(line: string): string | null {
  const stripped = line.trimStart();
  if (!stripped.startsWith(ASKED_PREFIX)) {
    return null;
  }
  const question = stripped.slice(ASKED_PREFIX.length).trim();
  return question || null;
}

export function isAskedLine(line: string): boolean {
  return parseAskedLine(line) !== null;
}

function splitLines(text: string): string[] {
  const lines = text.split(/\r\n|\r|\n/);
  // Python's splitlines() drops the empty string after a trailing newline.
  if (lines.length > 0 && lines[lines.length - 1] === "") {
    lines.pop();
  }
  return lines;
}

/** Every non-blank line the owner wrote, in order, without asked lines. */
export function ownerLines(text: string): string[] {
  return splitLines(text).filter(
    (line) => line.trim() !== "" && !isAskedLine(line),
  );
}

/** Every asked line, in order, with the owner's answer beneath it. */
export function askedExchanges(text: string): AskedExchange[] {
  const lines = splitLines(text);
  const exchanges: AskedExchange[] = [];
  lines.forEach((line, index) => {
    const question = parseAskedLine(line);
    if (question === null) {
      return;
    }
    const answer: string[] = [];
    for (const following of lines.slice(index + 1)) {
      if (following.trim() === "" || isAskedLine(following)) {
        break;
      }
      answer.push(following.trim());
    }
    exchanges.push({ question, answer: answer.join("\n") });
  });
  return exchanges;
}

/**
 * Append the asked line for `question` (or a `line` from the accept route,
 * which is already formatted and parses back to its question).
 */
export function appendAskedLine(
  text: string,
  question: string,
): { text: string; cursor: number } {
  const line = formatAskedLine(parseAskedLine(question) ?? question);
  const body = text.trimEnd();
  const next = body ? `${body}\n\n${line}\n` : `${line}\n`;
  return { text: next, cursor: next.length };
}
