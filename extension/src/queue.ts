// IndexedDB-backed event queue. Survives service-worker restarts (which is
// the whole reason we use it instead of an in-memory array).
//
// Schema:
//   db: jarvis_wellbeing
//   store: events (auto-incrementing id)

import { openDB, type IDBPDatabase } from "idb";
import type { WellbeingEvent } from "./api";

const DB_NAME = "jarvis_wellbeing";
const DB_VERSION = 1;
const STORE = "events";

type StoredEvent = WellbeingEvent & { _queuedAt: string };

let dbPromise: Promise<IDBPDatabase> | null = null;

function getDb(): Promise<IDBPDatabase> {
  if (!dbPromise) {
    dbPromise = openDB(DB_NAME, DB_VERSION, {
      upgrade(db) {
        if (!db.objectStoreNames.contains(STORE)) {
          db.createObjectStore(STORE, {
            keyPath: "id",
            autoIncrement: true,
          });
        }
      },
    });
  }
  return dbPromise;
}

export async function enqueue(event: WellbeingEvent): Promise<void> {
  const db = await getDb();
  const stored: StoredEvent = { ...event, _queuedAt: new Date().toISOString() };
  await db.add(STORE, stored);
}

export async function count(): Promise<number> {
  const db = await getDb();
  return db.count(STORE);
}

/**
 * Drain returns up to `limit` events with their internal ids. Caller is
 * responsible for calling `removeIds(ids)` after a successful POST. If the
 * POST fails, leave them — they'll be re-drained on the next flush.
 */
export async function peek(
  limit = 500,
): Promise<{ ids: number[]; events: WellbeingEvent[] }> {
  const db = await getDb();
  const tx = db.transaction(STORE, "readonly");
  const store = tx.objectStore(STORE);
  const ids: number[] = [];
  const events: WellbeingEvent[] = [];
  let cursor = await store.openCursor();
  while (cursor && events.length < limit) {
    const value = cursor.value as StoredEvent & { id?: number };
    const id = cursor.primaryKey as number;
    ids.push(id);
    // Strip our internal _queuedAt + id before sending.
    const { _queuedAt: _q, ...rest } = value;
    void _q;
    delete (rest as { id?: number }).id;
    events.push(rest as WellbeingEvent);
    cursor = await cursor.continue();
  }
  await tx.done;
  return { ids, events };
}

export async function removeIds(ids: number[]): Promise<void> {
  if (ids.length === 0) return;
  const db = await getDb();
  const tx = db.transaction(STORE, "readwrite");
  const store = tx.objectStore(STORE);
  for (const id of ids) {
    await store.delete(id);
  }
  await tx.done;
}

export async function clearAll(): Promise<void> {
  const db = await getDb();
  await db.clear(STORE);
}
