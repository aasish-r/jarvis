import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  CLIENT_ONLY_EFFECT_RESOURCES,
  EFFECT_RESOURCES,
  UNMAPPED_EFFECT_RESOURCES,
} from "../../lib/effects";

/**
 * The backend owns the closed token set (`EffectResource` in
 * `backend/app/core/effects.py`); the client owns what each token invalidates.
 * This test reads the real Python enum off disk so a new backend token cannot
 * be silently ignored: it must either be mapped in `EFFECT_RESOURCES` or be
 * listed in `UNMAPPED_EFFECT_RESOURCES` with a reason.
 *
 * Precedent for the `node:fs` read: `__tests__/lib/serviceWorkerClick.test.ts`.
 */

const here = import.meta.url.replace(/^file:\/\//, "");
const effectsPath = `${here.slice(0, here.lastIndexOf("/"))}/../../../../backend/app/core/effects.py`;

function backendEffectTokens(): string[] {
  const source = readFileSync(effectsPath, "utf8");
  const classStart = source.indexOf("class EffectResource(enum.StrEnum):");
  if (classStart === -1) {
    throw new Error(`EffectResource enum not found in ${effectsPath}`);
  }
  const tokens: string[] = [];
  for (const line of source.slice(classStart).split("\n").slice(1)) {
    // The enum body is indented; the first top-level line ends it.
    if (line.trim() !== "" && !line.startsWith(" ")) break;
    const member = /^\s{4}\w+\s*=\s*"([^"]+)"/.exec(line);
    if (member) tokens.push(member[1]);
  }
  if (tokens.length === 0) {
    throw new Error(`No EffectResource members parsed from ${effectsPath}`);
  }
  return tokens;
}

const BACKEND_TOKENS = backendEffectTokens();
const MAPPED = new Set(Object.keys(EFFECT_RESOURCES));
const UNMAPPED = new Set(Object.keys(UNMAPPED_EFFECT_RESOURCES));
const CLIENT_ONLY = new Set(Object.keys(CLIENT_ONLY_EFFECT_RESOURCES));

describe("EffectResource contract", () => {
  it("reads the closed token set from the backend", () => {
    expect(BACKEND_TOKENS).toEqual(
      expect.arrayContaining(["dayPlan", "profiles", "tasks", "timetable"]),
    );
  });

  it("maps or explicitly defers every backend token", () => {
    for (const token of BACKEND_TOKENS) {
      const mapped = MAPPED.has(token);
      const deferred = UNMAPPED.has(token);
      expect(
        mapped !== deferred,
        `'${token}' must be mapped in EFFECT_RESOURCES or listed in UNMAPPED_EFFECT_RESOURCES (exactly one)`,
      ).toBe(true);
    }
  });

  it("gives every intentionally-unmapped token a reason and a real backend token", () => {
    for (const [token, reason] of Object.entries(UNMAPPED_EFFECT_RESOURCES)) {
      expect(reason.trim().length, `'${token}' needs a reason`).toBeGreaterThan(
        0,
      );
      expect(BACKEND_TOKENS, `'${token}' is not a backend token`).toContain(
        token,
      );
    }
  });

  it("does not map a token the backend does not emit", () => {
    for (const token of MAPPED) {
      expect(
        BACKEND_TOKENS.includes(token) || CLIENT_ONLY.has(token),
        `'${token}' is mapped but neither a backend token nor client-only`,
      ).toBe(true);
    }
  });

  it("documents every client-only resource", () => {
    for (const [token, reason] of Object.entries(
      CLIENT_ONLY_EFFECT_RESOURCES,
    )) {
      expect(reason.trim().length, `'${token}' needs a reason`).toBeGreaterThan(
        0,
      );
      expect(MAPPED.has(token), `'${token}' must be mapped`).toBe(true);
      expect(
        BACKEND_TOKENS,
        `'${token}' must not be a backend token`,
      ).not.toContain(token);
    }
  });

  it("maps the plural profiles token to the profile reader", () => {
    expect(EFFECT_RESOURCES.profiles()).toEqual([["profiles"]]);
  });
});
