// Where the AMK comes from at app start.
// - Android shell: the KeyVault plugin keeps the AMK wrapped by an Android Keystore key (StrongBox if
//   available) and hands it to the page through an ECDH hand-off, so it arrives as a non-extractable
//   CryptoKey and its bytes are never a JS value.
// - Browser: a non-extractable CryptoKey kept in IndexedDB (structured clone), as the web client would.
// First run on either path: the spike reads a fake AMK from /seed/dev-amk.json. In Phase 1 it comes from
// the passkey PRF unwrap (crypto.md §1) instead.
import { Capacitor, registerPlugin } from "@capacitor/core";
import { b64uDecode, b64uEncode, type HandoffReply, importRaw, newHandoffKeyPair, openHandoff } from "./fieldcrypto.ts";

export interface KeyVaultPlugin {
  status(): Promise<{ hasKey: boolean; strongBox: boolean; securityLevel: string }>;
  provision(o: { userId: string; amk: string }): Promise<{ strongBox: boolean; securityLevel: string; ms: number }>;
  handoff(o: { userId: string; publicKey: string }): Promise<HandoffReply & { ms: number; keystoreMs: number; strongBox: boolean }>;
  launchArgs(): Promise<{ bench: boolean; reset?: boolean; proxy?: string; token?: string }>;
  saveResult(o: { json: string }): Promise<{ path: string }>;
  reset(): Promise<void>;
}

export const KeyVault = registerPlugin<KeyVaultPlugin>("KeyVault");
export const isNative = () => Capacitor.isNativePlatform();

export interface AmkResult {
  amk: CryptoKey;
  source: string;
  firstRun: boolean;
  /** Total time to get a usable AMK CryptoKey. */
  ms: number;
  /** Native-only breakdown. */
  keystoreMs?: number;
  nativeMs?: number;
  strongBox?: boolean;
}

async function devAmk(): Promise<{ userId: string; amk: string }> {
  const r = await fetch(new URL("seed/dev-amk.json", document.baseURI), { cache: "no-store" });
  if (!r.ok) throw new Error("no-dev-amk");
  return r.json();
}

// ---- browser: IndexedDB ------------------------------------------------------------------------
function idb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("jarvis-spike-keys", 1);
    req.onupgradeneeded = () => req.result.createObjectStore("keys");
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
function idbOp<T>(mode: IDBTransactionMode, f: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  return idb().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction("keys", mode);
        const req = f(tx.objectStore("keys"));
        tx.oncomplete = () => {
          db.close();
          resolve(req.result as T);
        };
        tx.onerror = () => reject(tx.error);
      }),
  );
}

async function webAmk(): Promise<AmkResult> {
  const t0 = performance.now();
  let amk = await idbOp<CryptoKey | undefined>("readonly", (s) => s.get("amk"));
  let firstRun = false;
  if (!amk) {
    firstRun = true;
    const d = await devAmk();
    amk = await importRaw(b64uDecode(d.amk), ["wrapKey", "unwrapKey"]);
    await idbOp("readwrite", (s) => s.put(amk, "amk"));
  }
  return { amk, source: "web-indexeddb", firstRun, ms: performance.now() - t0 };
}

// ---- Android: Keystore plugin ------------------------------------------------------------------
async function nativeAmk(userId: string): Promise<AmkResult> {
  const t0 = performance.now();
  const st = await KeyVault.status();
  let firstRun = false;
  if (!st.hasKey) {
    firstRun = true;
    const d = await devAmk();
    await KeyVault.provision({ userId, amk: d.amk });
  }
  const { pair, publicRaw } = await newHandoffKeyPair();
  const reply = await KeyVault.handoff({ userId, publicKey: b64uEncode(publicRaw) });
  const amk = await openHandoff(pair.privateKey, publicRaw, reply, userId);
  return {
    amk,
    source: `android-keystore-${reply.strongBox ? "strongbox" : "tee"}`,
    firstRun,
    ms: performance.now() - t0,
    keystoreMs: reply.keystoreMs,
    nativeMs: reply.ms,
    strongBox: reply.strongBox,
  };
}

export async function getAmk(userId: string): Promise<AmkResult> {
  return isNative() ? nativeAmk(userId) : webAmk();
}

export async function forgetAmk(): Promise<void> {
  if (isNative()) await KeyVault.reset();
  else await idbOp("readwrite", (s) => s.delete("amk"));
}
