// The one place this app stores anything: IndexedDB, one small key-value store. The service worker opens the
// same database to hand over shared text, so the name, version and store must stay in step with public/sw.js.
import type { KeepStore } from "vault";

const NAME = "jarvis";
const STORE = "kv";

let opened: Promise<IDBDatabase> | null = null;
/** Set once "Delete everything" starts: nothing may write again, or a late save would bring the weeks back. */
let ending = false;

function open(): Promise<IDBDatabase> {
  if (ending) return Promise.reject(new Error("deleting"));
  opened ??= new Promise((resolve, reject) => {
    const req = indexedDB.open(NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(STORE)) req.result.createObjectStore(STORE);
    };
    req.onsuccess = () => {
      const db = req.result;
      // Another tab is deleting everything: let go so it can.
      db.onversionchange = () => {
        db.close();
        opened = null;
      };
      resolve(db);
    };
    req.onerror = () => reject(req.error);
    req.onblocked = () => reject(new Error("blocked"));
  });
  return opened;
}

function run<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return open().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const req = fn(tx.objectStore(STORE));
        tx.oncomplete = () => resolve(req.result);
        tx.onerror = () => reject(tx.error);
        tx.onabort = () => reject(tx.error);
      }),
  );
}

export const get = <T>(key: string): Promise<T | undefined> => run("readonly", (s) => s.get(key) as IDBRequest<T>);
export const set = (key: string, value: unknown): Promise<unknown> => run("readwrite", (s) => s.put(value, key));
export const del = (key: string): Promise<unknown> => run("readwrite", (s) => s.delete(key));

/** Take a value and remove it in one step, so a shared message is used once. */
export async function take<T>(key: string): Promise<T | undefined> {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, "readwrite");
    const s = tx.objectStore(STORE);
    const req = s.get(key);
    req.onsuccess = () => {
      if (req.result !== undefined) s.delete(key);
    };
    tx.oncomplete = () => resolve(req.result as T | undefined);
    tx.onerror = () => reject(tx.error);
  });
}

/** Where the keep remembers its code and what it has synced. */
export const keepStore = (): KeepStore => ({
  get: async (k) => (await get<string>(`keep:${k}`)) ?? null,
  set: async (k, v) => {
    await set(`keep:${k}`, v);
  },
  remove: async (k) => {
    await del(`keep:${k}`);
  },
});

/** Ask the browser not to clear this site's storage when space runs low. It may say no; nothing else changes. */
export async function persist(): Promise<boolean> {
  try {
    if (await navigator.storage?.persisted?.()) return true;
    return (await navigator.storage?.persist?.()) ?? false;
  } catch {
    return false;
  }
}

/**
 * Everything this site stored in this browser: the database, caches, and the two web storages. From the first
 * line on, every write fails, and this waits until the browser says the database is gone. Another tab holding it
 * open is asked to let go (see `onversionchange`); false if it was still there after a few seconds.
 */
export async function wipe(): Promise<boolean> {
  ending = true;
  const db = await opened?.catch(() => null);
  // close() waits for a write already under way, then lets the delete go ahead.
  db?.close();
  opened = null;
  const gone = await new Promise<boolean>((resolve) => {
    const req = indexedDB.deleteDatabase(NAME);
    const late = setTimeout(() => resolve(false), 5000);
    req.onsuccess = () => {
      clearTimeout(late);
      resolve(true);
    };
    req.onerror = () => {
      clearTimeout(late);
      resolve(false);
    };
  });
  if ("caches" in self) for (const k of await caches.keys()) await caches.delete(k);
  try {
    localStorage.clear();
    sessionStorage.clear();
  } catch {
    // Storage can be switched off; there is nothing in it then.
  }
  return gone;
}
