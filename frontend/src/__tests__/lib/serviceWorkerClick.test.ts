import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

/**
 * The service worker is shipped as plain JS from `public/`, so it has no module
 * graph to import. Load the real file into a fake worker scope and drive its
 * `notificationclick` handler — the tap routing is what #209 changed.
 */
interface NotificationClickEvent {
  action: string;
  notification: {
    close: () => void;
    data: { url?: string; kind?: string };
  };
  waitUntil: (promise: Promise<unknown>) => void;
}

type ClickListener = (event: NotificationClickEvent) => void;
type AnyListener = (event: unknown) => void;

interface FakeWorkerScope {
  addEventListener: (type: string, listener: AnyListener) => void;
  clients: {
    matchAll: () => Promise<unknown[]>;
    openWindow: (url: string) => Promise<unknown>;
  };
  registration: { showNotification: () => Promise<void> };
  skipWaiting: () => void;
}

function loadWorker() {
  // happy-dom's `URL` cannot resolve a relative path against `import.meta.url`,
  // so derive the file's directory as a plain string and let `fs` walk up.
  const here = import.meta.url.replace(/^file:\/\//, "");
  const swPath = `${here.slice(0, here.lastIndexOf("/"))}/../../../public/sw.js`;
  const source = readFileSync(swPath, "utf8");
  const listeners: { click?: ClickListener } = {};
  const opened: string[] = [];
  const worker: FakeWorkerScope = {
    addEventListener: (type, listener) => {
      if (type === "notificationclick")
        listeners.click = listener as ClickListener;
    },
    skipWaiting: () => undefined,
    clients: {
      matchAll: async () => [],
      openWindow: async (url) => {
        opened.push(url);
        return null;
      },
    },
    registration: { showNotification: async () => undefined },
  };
  new Function("self", source)(worker);
  return { listeners, opened };
}

function click(
  listeners: { click?: ClickListener },
  { url, kind, action = "" }: { url: string; kind?: string; action?: string },
) {
  const clickListener = listeners.click;
  if (!clickListener)
    throw new Error("notificationclick listener not registered");
  let pending: Promise<unknown> = Promise.resolve();
  clickListener({
    action,
    notification: { close: vi.fn(), data: { url, kind } },
    waitUntil: (promise) => {
      pending = promise;
    },
  });
  return pending;
}

describe("service worker notification click routing", () => {
  it("opens the backend check-in deep link untouched on a plain focus tap", async () => {
    const { listeners, opened } = loadWorker();

    await click(listeners, {
      url: "/planner?slot_id=block-1&action=resolve",
      kind: "focus_checkin",
    });

    expect(opened).toEqual(["/planner?slot_id=block-1&action=resolve"]);
  });

  it("opens a task check-in deep link the same way", async () => {
    const { listeners, opened } = loadWorker();

    await click(listeners, {
      url: "/planner?slot_id=block-2&action=resolve",
      kind: "task_checkin",
    });

    expect(opened).toEqual(["/planner?slot_id=block-2&action=resolve"]);
  });

  it("still appends the OS action for snooze on a lead reminder", async () => {
    const { listeners, opened } = loadWorker();

    await click(listeners, {
      url: "/planner?slot_id=block-3",
      kind: "slot_lead",
      action: "snooze",
    });

    expect(opened).toEqual(["/planner?slot_id=block-3&action=snooze"]);
  });
});
