import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

/**
 * `src/index.css` is the single source of truth for colour tokens. A component
 * that retypes a token's hex value silently forks the palette: changing the
 * token would no longer change that component. This test reads the token
 * definitions from disk and scans every TypeScript source file under `src/`
 * for a quoted hex literal whose value equals one of them.
 *
 * Precedent for the `node:fs` read: `__tests__/lib/serviceWorkerClick.test.ts`.
 * Vite's raw glob supplies the source file set, so the narrow `node:fs` shim
 * (which declares only `readFileSync`) does not need widening.
 */

const here = import.meta.url.replace(/^file:\/\//, "");
const cssPath = `${here.slice(0, here.lastIndexOf("/"))}/../index.css`;
const THIS_FILE = "/src/__tests__/design-tokens.test.ts";

/** A quoted literal, e.g. `"#5e7056"` or `'#fff'`. */
const HEX_LITERAL = /(["'])(#[0-9a-fA-F]{3,8})\1/g;

/** A hex-valued colour token declaration in `index.css`, e.g. `--color-x: #abc;`. */
const TOKEN_DEFINITION = /^\s*(--color-[\w-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\s*;/gm;

interface DesignToken {
  name: string;
  /** Lowercase, with 3/4-digit shorthand expanded to 6/8 digits. */
  value: string;
}

interface Violation {
  file: string;
  literal: string;
  tokens: string[];
}

function normaliseHex(literal: string): string {
  const hex = literal.slice(1).toLowerCase();
  if (hex.length === 3 || hex.length === 4) {
    return `#${[...hex].map((digit) => digit + digit).join("")}`;
  }
  return `#${hex}`;
}

function parseDesignTokens(css: string): DesignToken[] {
  const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");
  return [...withoutComments.matchAll(TOKEN_DEFINITION)].map(
    ([, name, value]) => ({ name, value: normaliseHex(value) }),
  );
}

function indexTokensByName(tokens: DesignToken[]): Map<string, string[]> {
  const byValue = new Map<string, string[]>();
  for (const token of tokens) {
    const names = byValue.get(token.value) ?? [];
    names.push(token.name);
    byValue.set(token.value, names);
  }
  return byValue;
}

function findQuotedTokenValues(
  sources: Record<string, string>,
  tokensByValue: Map<string, string[]>,
): Violation[] {
  const violations: Violation[] = [];
  for (const [path, source] of Object.entries(sources)) {
    if (path === THIS_FILE || path.includes("/node_modules/")) continue;
    for (const match of source.matchAll(HEX_LITERAL)) {
      const literal = match[2];
      const tokens = tokensByValue.get(normaliseHex(literal));
      if (tokens) {
        violations.push({
          file: path.replace(/^\//, ""),
          literal,
          tokens,
        });
      }
    }
  }
  return violations.sort(
    (a, b) =>
      a.file.localeCompare(b.file) || a.literal.localeCompare(b.literal),
  );
}

function failureMessage(violations: Violation[]): string {
  return [
    "Hard-coded design-token colours found. Use the token's CSS variable instead:",
    ...violations.map(
      ({ file, literal, tokens }) =>
        `  ${file}:${literal} → ${tokens
          .map((token) => `var(${token})`)
          .join(" or ")}`,
    ),
  ].join("\n");
}

const DESIGN_TOKENS = parseDesignTokens(readFileSync(cssPath, "utf8"));
const TOKENS_BY_VALUE = indexTokensByName(DESIGN_TOKENS);
const SOURCE_FILES = import.meta.glob<string>("/src/**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("design token colour literals", () => {
  it("normalises literals to lowercase and expands shorthand", () => {
    expect(normaliseHex("#AbCdEf")).toBe("#abcdef");
    expect(normaliseHex("#ABC")).toBe("#aabbcc");
  });

  it("parses the hex colour tokens from index.css", () => {
    expect(DESIGN_TOKENS.map((token) => token.name)).toContain(
      "--color-life-personal-text",
    );
    expect(
      DESIGN_TOKENS.every((token) =>
        /^#(?:[0-9a-f]{6}|[0-9a-f]{8})$/.test(token.value),
      ),
    ).toBe(true);
  });

  it("scans the TypeScript sources under src/", () => {
    expect(Object.keys(SOURCE_FILES).length).toBeGreaterThan(0);
  });

  it("does not retype a design token value as a quoted literal", () => {
    const violations = findQuotedTokenValues(SOURCE_FILES, TOKENS_BY_VALUE);
    expect(violations, failureMessage(violations)).toEqual([]);
  });
});
