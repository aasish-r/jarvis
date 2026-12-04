// Background service worker.
//
// Responsibilities:
//   - Listen on chrome.tabs / chrome.windows / chrome.idle and emit
//     engagement events for allowlisted domains.
//   - Queue events into IndexedDB (queue.ts) so they survive SW restarts.
//   - Flush the queue every N minutes via chrome.alarms; final flush on
//     onSuspend.
//   - Refresh the server config on every successful flush.
//   - Skip incognito tabs entirely (manifest is "incognito": "split" but
//     we double-check tab.incognito on every event).

import {
  getConfig,
  getPauseContext,
  postEvents,
  postPause,
  type PauseOutcome,
  type PauseReply,
  type WellbeingEvent,
} from "./src/api";
import { extractDomain, isAllowed } from "./src/classifier";
import { decidePause, type PauseView } from "./src/pause";
import {
  count,
  enqueue,
  peek,
  removeIds,
} from "./src/queue";
import {
  getJarvisUrl,
  getOpenUntil,
  getPauseCache,
  setOpenUntil,
  setPauseCache,
  getStoredConfig,
  setLastFlushAt,
  setQueuedCount,
  setRemoteConfig,
  DEFAULT_FLUSH_INTERVAL_SECONDS,
} from "./src/storage";

const FLUSH_ALARM = "jarvis-wellbeing-flush";

// In-memory state (reset on every SW restart, which is fine — we re-derive
// from chrome.tabs.query when needed). The "focused tab" record is what
// drives tab_focused/tab_blurred pairing.
type FocusedRecord = {
  tabId: number;
  windowId: number;
  domain: string;
  title: string | undefined;
};
let focused: FocusedRecord | null = null;

// Maps tabId -> domain at the time we observed it as an allowlist tab.
// Used so we can emit tab_closed even after we've lost access to the URL.
const knownAllowlistTabs = new Map<number, { domain: string; title?: string }>();

// ─── helpers ────────────────────────────────────────────────────────────────

function nowIso(): string {
  return new Date().toISOString();
}

async function logQueueDepth(): Promise<void> {
  const n = await count();
  await setQueuedCount(n);
}

async function captureTitles(): Promise<boolean> {
  const cfg = await getStoredConfig();
  return cfg.captureTitles;
}

async function getAllowlist(): Promise<string[]> {
  const cfg = await getStoredConfig();
  return cfg.allowlist;
}

async function isConnected(): Promise<boolean> {
  const cfg = await getStoredConfig();
  return Boolean(cfg.deviceToken && cfg.jarvisUrl);
}

async function emit(event: Omit<WellbeingEvent, "occurred_at"> & {
  occurred_at?: string;
}): Promise<void> {
  if (!(await isConnected())) return;
  const titlesOn = await captureTitles();
  const finalEvent: WellbeingEvent = {
    event_type: event.event_type,
    domain: event.domain,
    occurred_at: event.occurred_at ?? nowIso(),
    title: titlesOn ? (event.title ?? null) : null,
    data: event.data ?? null,
  };
  await enqueue(finalEvent);
  await logQueueDepth();
}

async function tabIsAllowed(
  tab: chrome.tabs.Tab,
): Promise<{ allowed: boolean; domain: string | null }> {
  if (tab.incognito) return { allowed: false, domain: null };
  const domain = extractDomain(tab.url ?? tab.pendingUrl ?? undefined);
  if (!domain) return { allowed: false, domain: null };
  const allowlist = await getAllowlist();
  return { allowed: isAllowed(domain, allowlist), domain };
}

// ─── focus transitions ─────────────────────────────────────────────────────

async function setFocused(
  next: FocusedRecord | null,
  reason: string,
): Promise<void> {
  // If we already had a focused allowlist tab, blur it first.
  if (focused) {
    if (
      !next ||
      next.tabId !== focused.tabId ||
      next.domain !== focused.domain
    ) {
      await emit({
        event_type: "tab_blurred",
        domain: focused.domain,
        title: focused.title,
        data: { reason },
      });
    } else {
      // Same tab, same domain — no-op.
      return;
    }
  }
  focused = next;
  if (next) {
    await emit({
      event_type: "tab_focused",
      domain: next.domain,
      title: next.title,
    });
  }
}

async function evaluateActiveTab(reason: string): Promise<void> {
  if (!(await isConnected())) {
    await setFocused(null, reason);
    return;
  }
  // Find the focused window's active tab.
  const windows = await chrome.windows.getAll({ populate: false });
  const focusedWindow = windows.find((w) => w.focused && !w.incognito);
  if (!focusedWindow || focusedWindow.id === undefined) {
    await setFocused(null, reason);
    return;
  }
  const [activeTab] = await chrome.tabs.query({
    windowId: focusedWindow.id,
    active: true,
  });
  if (!activeTab || activeTab.id === undefined) {
    await setFocused(null, reason);
    return;
  }
  const { allowed, domain } = await tabIsAllowed(activeTab);
  if (!allowed || !domain) {
    await setFocused(null, reason);
    return;
  }
  knownAllowlistTabs.set(activeTab.id, {
    domain,
    title: activeTab.title ?? undefined,
  });
  await setFocused(
    {
      tabId: activeTab.id,
      windowId: activeTab.windowId,
      domain,
      title: activeTab.title ?? undefined,
    },
    reason,
  );
}

// ─── chrome.* listeners ────────────────────────────────────────────────────

chrome.tabs.onActivated.addListener(async (info) => {
  await evaluateActiveTab("tab_activated");
  // Refresh focus windows, then ask the tab to re-check: a block that started
  // while the tab sat open pauses it on the next visit.
  await refreshPauseContext(PAUSE_ACTIVATION_MIN_AGE_MS);
  try {
    await chrome.tabs.sendMessage(info.tabId, { type: "PAUSE_CHECK" });
  } catch {
    // No content script on this page (chrome://, store, etc.).
  }
});

chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (tab.incognito) return;
  // Track tab_opened for allowlist URLs once they finish loading.
  if (changeInfo.status === "complete") {
    const { allowed, domain } = await tabIsAllowed(tab);
    if (allowed && domain) {
      const wasKnown = knownAllowlistTabs.has(tabId);
      knownAllowlistTabs.set(tabId, {
        domain,
        title: tab.title ?? undefined,
      });
      if (!wasKnown) {
        await emit({
          event_type: "tab_opened",
          domain,
          title: tab.title ?? undefined,
        });
      }
      // If this updated tab is the active focused tab, reconcile focus
      // (URL change in same tab should re-fire focused for new domain).
      if (tab.active && focused && focused.tabId === tabId) {
        if (focused.domain !== domain) {
          await setFocused(
            {
              tabId,
              windowId: tab.windowId,
              domain,
              title: tab.title ?? undefined,
            },
            "url_change",
          );
        }
      } else if (tab.active) {
        await evaluateActiveTab("url_change_active");
      }
    } else {
      // Domain no longer allowlisted (or off-list URL); drop tracking.
      if (knownAllowlistTabs.has(tabId)) {
        knownAllowlistTabs.delete(tabId);
      }
      if (focused && focused.tabId === tabId) {
        await setFocused(null, "url_change_offlist");
      }
    }
  }
  // Title-only updates: refresh our cached title for already-known tabs.
  if (changeInfo.title && knownAllowlistTabs.has(tabId)) {
    const rec = knownAllowlistTabs.get(tabId)!;
    rec.title = changeInfo.title;
    if (focused && focused.tabId === tabId) {
      focused.title = changeInfo.title;
    }
  }
});

chrome.tabs.onRemoved.addListener(async (tabId) => {
  const rec = knownAllowlistTabs.get(tabId);
  if (!rec) return;
  knownAllowlistTabs.delete(tabId);
  await emit({
    event_type: "tab_closed",
    domain: rec.domain,
    title: rec.title,
  });
  if (focused && focused.tabId === tabId) {
    await setFocused(null, "tab_closed");
  }
});

chrome.windows.onFocusChanged.addListener(async (windowId) => {
  if (windowId === chrome.windows.WINDOW_ID_NONE) {
    // Browser lost OS focus.
    await setFocused(null, "window_blur");
    return;
  }
  await evaluateActiveTab("window_focus");
});

// ─── idle ──────────────────────────────────────────────────────────────────

chrome.idle.setDetectionInterval(30);
chrome.idle.onStateChanged.addListener(async (state) => {
  if (state === "active") return;
  if (!focused) return;
  // System idle while a focused-and-audible tab is playing media is not idle —
  // user is watching/listening with the tab in focus (e.g., long YouTube video,
  // movie). Background music with the tab unfocused already terminates via the
  // tab_blurred path; we never reach here in that case because focused is null.
  try {
    const tab = await chrome.tabs.get(focused.tabId);
    if (tab.audible) return;
  } catch {
    // Tab vanished — fall through and emit terminator.
  }
  // idle or locked → emit idle_30s for current focused tab and clear focus.
  await emit({
    event_type: "idle_30s",
    domain: focused.domain,
    title: focused.title,
    data: { state },
  });
  // Treat as a blur (so the next active will re-emit focused).
  await emit({
    event_type: "tab_blurred",
    domain: focused.domain,
    title: focused.title,
    data: { reason: "idle" },
  });
  focused = null;
});

// ─── runtime messages (popup + content script) ─────────────────────────────

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  // We can't await directly inside the listener and still return true
  // synchronously — wrap in an IIFE.
  (async () => {
    try {
      if (message?.type === "FLUSH_NOW") {
        await flush();
        sendResponse({ ok: true });
        return;
      }
      if (message?.type === "REFRESH_CONFIG") {
        await refreshConfig();
        sendResponse({ ok: true });
        return;
      }
      if (message?.type === "PAUSE_CHECK") {
        const view = await pauseViewFor(sender.tab, message.host as string);
        sendResponse({ ok: true, view });
        return;
      }
      if (message?.type === "PAUSE_SUBMIT") {
        sendResponse(await submitPause(sender.tab, message));
        return;
      }
      if (message?.type === "PAUSE_CLOSE_TAB") {
        if (sender.tab?.id !== undefined) await chrome.tabs.remove(sender.tab.id);
        sendResponse({ ok: true });
        return;
      }
      if (message?.type === "PAUSE_OPEN_PLANNER") {
        await openPlanner(message.task_id as string);
        sendResponse({ ok: true });
        return;
      }
      if (message?.type === "SCROLL_BURST") {
        await handleScrollBurst(
          sender.tab,
          message.distance_px as number,
        );
        sendResponse({ ok: true });
        return;
      }
      sendResponse({ ok: false, error: "unknown_message" });
    } catch (e) {
      sendResponse({ ok: false, error: (e as Error).message });
    }
  })();
  return true; // keep the channel open for async sendResponse
});

async function handleScrollBurst(
  tab: chrome.tabs.Tab | undefined,
  distancePx: number,
): Promise<void> {
  if (!tab || tab.incognito) return;
  const { allowed, domain } = await tabIsAllowed(tab);
  if (!allowed || !domain) return;
  await emit({
    event_type: "scroll_burst",
    domain,
    title: tab.title ?? undefined,
    data: { distance_px: Math.round(distancePx) },
  });
}

// ─── the pause (#557) ──────────────────────────────────────────────────────
// Decide from the cached focus windows so the card never waits on the network
// when a block is running. The cache is refreshed on the alarm cadence and on
// tab activation. Outside focus nothing pauses and nothing is asked.

const PAUSE_ACTIVATION_MIN_AGE_MS = 10_000;
const PAUSE_STALE_MS = 60_000;
const PAUSE_REFRESH_TIMEOUT_MS = 1_500;

async function refreshPauseContext(minAgeMs = 0): Promise<void> {
  if (!(await isConnected())) return;
  const cached = await getPauseCache();
  if (cached && Date.now() - cached.fetchedAt < minAgeMs) return;
  try {
    const ctx = await getPauseContext();
    await setPauseCache(ctx, Date.now());
  } catch (e) {
    console.warn("pause context refresh failed", e);
  }
}

async function pauseViewFor(
  tab: chrome.tabs.Tab | undefined,
  host: string,
): Promise<PauseView | null> {
  if (!tab || tab.incognito || !host || !(await isConnected())) return null;
  const h = host.toLowerCase().replace(/^www\./, "");
  let cached = await getPauseCache();
  let view = decidePause(
    cached?.context ?? null,
    h,
    Date.now(),
    await getOpenUntil(),
  );
  // The cache says nothing is running; if it is stale a block may have
  // started since. One quick look, bounded so the page is never held up.
  if (!view && (!cached || Date.now() - cached.fetchedAt > PAUSE_STALE_MS)) {
    await Promise.race([
      refreshPauseContext(),
      new Promise((r) => setTimeout(r, PAUSE_REFRESH_TIMEOUT_MS)),
    ]);
    cached = await getPauseCache();
    view = decidePause(
      cached?.context ?? null,
      h,
      Date.now(),
      await getOpenUntil(),
    );
  }
  return view;
}

async function submitPause(
  tab: chrome.tabs.Tab | undefined,
  message: {
    outcome: PauseOutcome;
    view: PauseView;
    occurred_at?: string;
    answer?: string;
    shortcut?: string;
  },
): Promise<{ ok: boolean; reply: PauseReply | null }> {
  const { outcome, view } = message;
  const host =
    extractDomain(tab?.url ?? undefined) ?? view.domainKey;
  let reply: PauseReply | null = null;
  let openMinutes = view.openMinutes;
  try {
    const res = await postPause({
      outcome,
      platform: "web",
      domain: host,
      time_block_id: view.timeBlockId,
      occurred_at: message.occurred_at,
      ...(outcome === "answered"
        ? { answer: message.answer, shortcut: message.shortcut }
        : {}),
    });
    reply = res.reply;
    openMinutes = res.open_minutes;
  } catch (e) {
    // The pause never blocks: if Jarvis is unreachable the site still opens.
    console.warn("pause post failed", e);
  }
  // Skip and answer let the site open for a while without pausing again.
  if (outcome !== "back") {
    const now = Date.now();
    await setOpenUntil(view.domainKey, now + openMinutes * 60_000, now);
  }
  return { ok: true, reply };
}

// The frontend lives on the API origin in production; locally it is Vite's 5173.
async function openPlanner(taskId: string): Promise<void> {
  const api = await getJarvisUrl();
  if (!api) return;
  const u = new URL(api);
  if (u.hostname === "localhost" || u.hostname === "127.0.0.1") u.port = "5173";
  u.pathname = "/planner";
  u.search = `?split_task=${encodeURIComponent(taskId)}`;
  await chrome.tabs.create({ url: u.toString() });
}

// ─── flush ─────────────────────────────────────────────────────────────────

async function flush(): Promise<void> {
  if (!(await isConnected())) return;
  const { ids, events } = await peek(500);
  if (events.length === 0) {
    await setLastFlushAt(nowIso());
    await refreshConfig().catch((e) =>
      console.warn("config refresh during flush failed", e),
    );
    return;
  }
  // User-controlled belt-and-braces filter: if the options page has the
  // "Capture page titles" toggle OFF, strip title from every queued event
  // right before it leaves the browser. Server-side per-domain capture_titles
  // is still the authoritative filter — this just guarantees titles never
  // even cross the wire when the user has opted out client-side.
  const userOpts = await chrome.storage.local.get(["options"]);
  const captureTitlesPref =
    (userOpts.options as { capture_titles?: boolean } | undefined)
      ?.capture_titles;
  const outbound: WellbeingEvent[] =
    captureTitlesPref === false
      ? events.map((e) => ({ ...e, title: null }))
      : events;
  try {
    await postEvents(outbound);
    await removeIds(ids);
    await setLastFlushAt(nowIso());
    await logQueueDepth();
  } catch (e) {
    console.warn("flush failed; events stay queued", e);
    return; // leave events for next flush
  }
  // Refresh config piggybacked on flush so allowlist + interval stay fresh.
  try {
    await refreshConfig();
  } catch (e) {
    console.warn("config refresh after flush failed", e);
  }
}

async function refreshConfig(): Promise<void> {
  if (!(await isConnected())) return;
  const cfg = await getConfig();
  const stored = await getStoredConfig();
  await setRemoteConfig({
    allowlist: cfg.tracked_domains,
    flushIntervalSeconds: cfg.flush_interval_seconds,
    captureTitles: cfg.capture_titles,
    captureIncognito: cfg.capture_incognito,
  });
  if (
    stored.flushIntervalSeconds !== cfg.flush_interval_seconds ||
    !stored.flushIntervalSeconds
  ) {
    await registerFlushAlarm(cfg.flush_interval_seconds);
  }
}

async function registerFlushAlarm(seconds: number): Promise<void> {
  // chrome.alarms uses minutes; respect Chrome's 30s minimum (we'll round up).
  const minutes = Math.max(0.5, seconds / 60);
  await chrome.alarms.clear(FLUSH_ALARM);
  await chrome.alarms.create(FLUSH_ALARM, { periodInMinutes: minutes });
}

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== FLUSH_ALARM) return;
  await refreshPauseContext();
  await flush();
});

// ─── lifecycle ─────────────────────────────────────────────────────────────

chrome.runtime.onInstalled.addListener(async () => {
  const cfg = await getStoredConfig();
  await registerFlushAlarm(
    cfg.flushIntervalSeconds || DEFAULT_FLUSH_INTERVAL_SECONDS,
  );
  await evaluateActiveTab("install");
});

chrome.runtime.onStartup.addListener(async () => {
  const cfg = await getStoredConfig();
  await registerFlushAlarm(
    cfg.flushIntervalSeconds || DEFAULT_FLUSH_INTERVAL_SECONDS,
  );
  // Drain anything that was queued before we shut down.
  await refreshPauseContext();
  await flush();
  await evaluateActiveTab("startup");
});

chrome.runtime.onSuspend.addListener(() => {
  // Best-effort final flush. We can't await here, but the call kicks off
  // the postEvents promise; if Chrome kills us mid-flight, the events
  // remain in IndexedDB and get drained on next startup.
  void flush();
});

// On every cold start of the SW (not just install/startup), make sure the
// alarm is registered and we have a current focused-tab snapshot.
(async () => {
  try {
    const cfg = await getStoredConfig();
    await registerFlushAlarm(
      cfg.flushIntervalSeconds || DEFAULT_FLUSH_INTERVAL_SECONDS,
    );
    if (cfg.deviceToken && cfg.jarvisUrl) {
      void refreshPauseContext(PAUSE_ACTIVATION_MIN_AGE_MS);
      await evaluateActiveTab("sw_cold_start");
    }
    await logQueueDepth();
  } catch (e) {
    console.warn("background cold-start init failed", e);
  }
})();
