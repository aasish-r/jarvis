// Mirrors backend/tests/domains/test_journal_asked_lines.py case for case.
import { describe, expect, it } from "vitest";
import {
  ASKED_PREFIX,
  appendAskedLine,
  askedExchanges,
  formatAskedLine,
  isAskedLine,
  ownerLines,
  parseAskedLine,
} from "../../lib/journalAskedLines";

const QUESTION = '"Renew passport" has waited 55 days. Still want it?';
const ENTRY = [
  "Ran 5k before lunch.",
  "",
  `Jarvis asked: ${QUESTION}`,
  "Let it go, the trip is off.",
  "Maybe next year.",
  "",
  "Jarvis asked: How did you sleep?",
  "",
  "Long day.",
].join("\n");

describe("journal asked lines", () => {
  it("uses a plain-text prefix", () => {
    expect(ASKED_PREFIX).toBe("Jarvis asked: ");
  });

  it("formats one marked line", () => {
    expect(formatAskedLine(QUESTION)).toBe(`Jarvis asked: ${QUESTION}`);
  });

  it("folds newlines and runs of space", () => {
    expect(formatAskedLine("  How did\n  you   sleep? ")).toBe(
      "Jarvis asked: How did you sleep?",
    );
  });

  it.each(["", "   ", "\n"])("rejects an empty question %j", (question) => {
    expect(() => formatAskedLine(question)).toThrow();
  });

  it.each<[string, string | null]>([
    [`Jarvis asked: ${QUESTION}`, QUESTION],
    ["   Jarvis asked: How did you sleep?  ", "How did you sleep?"],
    ["Jarvis asked: ", null],
    ["jarvis asked: lower case is the owner's", null],
    ["I said Jarvis asked: nothing", null],
    ["Ran 5k before lunch.", null],
  ])("parses only marked lines: %j", (line, question) => {
    expect(parseAskedLine(line)).toBe(question);
    expect(isAskedLine(line)).toBe(question !== null);
  });

  it("round-trips a formatted line", () => {
    expect(parseAskedLine(formatAskedLine(QUESTION))).toBe(QUESTION);
  });

  it("owner lines drop asked lines and blanks", () => {
    expect(ownerLines(ENTRY)).toEqual([
      "Ran 5k before lunch.",
      "Let it go, the trip is off.",
      "Maybe next year.",
      "Long day.",
    ]);
  });

  it("pairs each question with the lines beneath it", () => {
    expect(askedExchanges(ENTRY)).toEqual([
      {
        question: QUESTION,
        answer: "Let it go, the trip is off.\nMaybe next year.",
      },
      { question: "How did you sleep?", answer: "" },
    ]);
  });

  it("stops an answer at the next asked line", () => {
    const text = "Jarvis asked: One?\nyes\nJarvis asked: Two?\nno";
    expect(askedExchanges(text)).toEqual([
      { question: "One?", answer: "yes" },
      { question: "Two?", answer: "no" },
    ]);
  });

  it("appends to an empty entry with the cursor beneath", () => {
    const { text, cursor } = appendAskedLine("", QUESTION);
    expect(text).toBe(`Jarvis asked: ${QUESTION}\n`);
    expect(cursor).toBe(text.length);
  });

  it("appends after text with one blank line", () => {
    const { text, cursor } = appendAskedLine(
      "Ran 5k before lunch.\n\n\n",
      "How did you sleep?",
    );
    expect(text).toBe(
      "Ran 5k before lunch.\n\nJarvis asked: How did you sleep?\n",
    );
    expect(cursor).toBe(text.length);
  });

  it("accepts the accept route's already formatted line", () => {
    expect(appendAskedLine("", formatAskedLine(QUESTION)).text).toBe(
      `Jarvis asked: ${QUESTION}\n`,
    );
  });
});
