// Page-side RPC client for the engine worker.
import type { ToolOutput } from "./cache.ts";
import workerUrl from "./engine.worker.ts?worker&url";

// Trusted Types (enforced by the page CSP): the only script URL the page may load is its own worker.
const policy = (globalThis as any).trustedTypes?.createPolicy("jarvis-worker", {
  createScriptURL: (u: string) => {
    const url = new URL(u, location.href);
    if (url.origin !== location.origin || !/\/engine\.worker[-\w]*\.(js|ts)$/.test(url.pathname)) throw new TypeError("blocked-script-url");
    return url.href;
  },
});

export interface SyncResult {
  bytes: number;
  encodedBytes: number;
  rows: number;
  fetchMs: number;
  parseMs: number;
  insertMs: number;
  totalMs: number;
  dbBytes: number;
}

export interface Counts {
  transactions: number;
  focus_sessions: number;
  tasks: number;
  today?: string;
  userId?: string;
  dbBytes: number;
  vfs: string;
}

export interface Engine {
  readonly mode: "worker" | "main";
  open(): Promise<{ vfs: string; vfsError?: string; sqlite: string; ms: number }>;
  reset(): Promise<void>;
  sync(url: string): Promise<SyncResult>;
  /** The CryptoKey is structured-cloned into the worker: it stays non-extractable there. */
  setKey(amk: CryptoKey): Promise<void>;
  dropCaches(): Promise<void>;
  buildIndex(): Promise<{ ms: number; rows: number; blobBytes: number }>;
  dropIndex(): Promise<void>;
  counts(): Promise<Counts>;
  tool(name: string, input: unknown): Promise<ToolOutput>;
  spin(iters: number): Promise<{ ms: number }>;
}

/** The real path: SQLite on OPFS and all decryption in a dedicated worker. */
export class WorkerEngine implements Engine {
  readonly mode = "worker" as const;
  private worker = new Worker(policy ? policy.createScriptURL(workerUrl) : workerUrl, { type: "module" });
  private next = 1;
  private pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();

  constructor() {
    this.worker.onmessage = (e: MessageEvent<{ id: number; ok: boolean; result?: unknown; error?: string }>) => {
      const p = this.pending.get(e.data.id);
      if (!p) return;
      this.pending.delete(e.data.id);
      if (e.data.ok) p.resolve(e.data.result);
      else p.reject(new Error(e.data.error));
    };
  }

  private call<T>(op: string, ...args: unknown[]): Promise<T> {
    const id = this.next++;
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, op, args });
    });
  }

  open = () => this.call<{ vfs: string; vfsError?: string; sqlite: string; ms: number }>("open");
  reset = () => this.call<void>("reset");
  sync = (url: string) => this.call<SyncResult>("sync", url);
  setKey = (amk: CryptoKey) => this.call<void>("setKey", amk);
  dropCaches = () => this.call<void>("dropCaches");
  buildIndex = () => this.call<{ ms: number; rows: number; blobBytes: number }>("buildIndex");
  dropIndex = () => this.call<void>("dropIndex");
  counts = () => this.call<Counts>("counts");
  tool = (name: string, input: unknown) => this.call<ToolOutput>("tool", name, input);
  spin = (iters: number) => this.call<{ ms: number }>("spin", iters);
  terminate = () => this.worker.terminate();
}

/** Benchmark-only: the same engine on the page's main thread (in-memory SQLite), so CPU throttling applies. */
export async function mainThreadEngine(): Promise<Engine> {
  const { makeOps } = await import("./engine-core.ts");
  const ops = makeOps({ opfs: false });
  return {
    mode: "main",
    open: ops.open,
    reset: ops.reset,
    sync: ops.sync,
    setKey: async (k) => ops.setKey(k),
    dropCaches: async () => ops.dropCaches(),
    buildIndex: ops.buildIndex,
    dropIndex: async () => ops.dropIndex(),
    counts: async () => ops.counts(),
    tool: ops.tool,
    spin: async (n) => ops.spin(n),
  };
}
