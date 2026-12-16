// Data engine worker: SQLite (sqlite-wasm on OPFS via the SAH-pool VFS) + WebCrypto decryption + tools.
// Plaintext exists only in this worker's memory and in the page; the only network call is the seed download.
import { makeOps } from "./engine-core.ts";

const ops = makeOps({ opfs: true }) as Record<string, (...a: any[]) => unknown>;

self.onmessage = async (e: MessageEvent<{ id: number; op: string; args: any[] }>) => {
  const { id, op, args } = e.data;
  try {
    const fn = ops[op];
    if (!fn) throw new Error("unknown-op");
    const result = await fn(...args);
    (self as unknown as Worker).postMessage({ id, ok: true, result });
  } catch (err) {
    // Error codes only: never echo content.
    (self as unknown as Worker).postMessage({ id, ok: false, error: err instanceof Error ? err.message.slice(0, 80) : "error" });
  }
};
