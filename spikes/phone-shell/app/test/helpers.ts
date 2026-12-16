import { readFileSync } from "node:fs";
import sqlite3InitModule from "@sqlite.org/sqlite-wasm";
import { Cache } from "../src/cache.ts";
import { b64uDecode, importRaw } from "../src/fieldcrypto.ts";
import type { Seed } from "../src/schema.ts";

const app = new URL("..", import.meta.url);
export const readJson = <T>(rel: string): T => JSON.parse(readFileSync(new URL(rel, app), "utf8")) as T;

export interface Expected {
  today: string;
  yearFrom: string;
  spendThisYearPaise: Record<string, number>;
  txThisYear: number;
  focusTodayMinutes: number;
  focusTodaySessions: number;
  openTasks: number;
}

/** In-memory SQLite (sqlite-wasm in Node) loaded with the generated seed and unlocked. */
export async function loadedCache(): Promise<{ cache: Cache; seed: Seed; expected: Expected }> {
  const sqlite3 = await sqlite3InitModule();
  const cache = new Cache(new sqlite3.oo1.DB(":memory:", "c"));
  const seed = readJson<Seed>("public/seed/year.json");
  cache.ingest(seed);
  const { amk } = readJson<{ amk: string }>("public/seed/dev-amk.json");
  cache.setKey(await importRaw(b64uDecode(amk), ["wrapKey", "unwrapKey"]));
  return { cache, seed, expected: readJson<Expected>(".seed/expected.json") };
}
