// Key custody for the helper (crypto.md §1). The KEK is a non-extractable AES-256-GCM CryptoKey kept in the
// extension's IndexedDB; only DEKs wrapped by it (`w1.` strings) are ever persisted. No key material is logged.
export const KEK_ID = "kek:ext:1";
const enc = new TextEncoder();

export function b64uEncode(b: Uint8Array): string {
  let s = "";
  for (const x of b) s += String.fromCharCode(x);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
export function b64uDecode(s: string): Uint8Array<ArrayBuffer> {
  const p = s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob(p);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export const dekKeyId = (category: string) => `dek:${category}:1`;
const wrapAad = (userId: string, wrappedKeyId: string) => enc.encode(`jarvis-wrap-v1|${userId}|${wrappedKeyId}|${KEK_ID}`);

// ---- KEK in IndexedDB (structured clone keeps it non-extractable) ---------------------------------
function idb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open("jarvis-helper", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("keys");
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}
async function idbGet(): Promise<CryptoKey | undefined> {
  const db = await idb();
  return new Promise((resolve, reject) => {
    const q = db.transaction("keys").objectStore("keys").get(KEK_ID);
    q.onsuccess = () => resolve(q.result as CryptoKey | undefined);
    q.onerror = () => reject(q.error);
  });
}
async function idbPut(k: CryptoKey): Promise<void> {
  const db = await idb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("keys", "readwrite");
    tx.objectStore("keys").put(k, KEK_ID);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

/** The KEK, created on first use. Never extractable, so even this extension's own code cannot export it. */
export async function getKek(create: boolean): Promise<CryptoKey | undefined> {
  const have = await idbGet();
  if (have || !create) return have;
  const k = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  await idbPut(k);
  return k;
}

/** Wraps raw DEK bytes into the `w1.` format and zeroes the input. */
export async function wrapDek(kek: CryptoKey, userId: string, category: string, dek: Uint8Array<ArrayBuffer>): Promise<string> {
  if (dek.length !== 32) throw new Error("dek-must-be-32-bytes");
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const kid = dekKeyId(category);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: wrapAad(userId, kid) }, kek, dek));
  dek.fill(0);
  return `w1.${KEK_ID}.${b64uEncode(iv)}.${b64uEncode(ct)}`;
}

/** Unwraps one DEK to a b64u string for a grant body. The caller must drop the string right after use. */
export async function unwrapDekB64u(kek: CryptoKey, userId: string, category: string, stored: string): Promise<string> {
  const [v, kekId, iv, ct] = stored.split(".");
  if (v !== "w1" || kekId !== KEK_ID || !iv || !ct) throw new Error("bad-wrapped-key");
  const raw = new Uint8Array(
    await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64uDecode(iv), additionalData: wrapAad(userId, dekKeyId(category)) }, kek, b64uDecode(ct)),
  );
  const out = b64uEncode(raw);
  raw.fill(0);
  return out;
}
