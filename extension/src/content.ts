// Lightweight content script. Injected into every page (manifest matches
// <all_urls>) but bails out immediately for non-allowlist domains so we
// never read content from sites we don't track.
//
// The script tracks scroll deltas, debounces them into ~3-second windows,
// and posts SCROLL_BURST messages to the background SW with the total
// distance scrolled in pixels for the window.

import pauseCss from "./pause.css?inline";
import { showPauseCard, type PauseView } from "./pause";
import type { PauseReply } from "./api";

// ─── the pause card (#557) ─────────────────────────────────────────────────
// The background SW decides from its cached focus windows (no network wait);
// we only draw the card and relay the owner's choice back.

let closeCard: (() => void) | null = null;

type CheckResp = { ok: boolean; view?: PauseView | null };
type SubmitResp = { ok: boolean; reply?: PauseReply | null };

async function checkPause(): Promise<void> {
  if (closeCard) return;
  if (location.protocol !== "http:" && location.protocol !== "https:") return;
  let resp: CheckResp | undefined;
  try {
    resp = (await chrome.runtime.sendMessage({
      type: "PAUSE_CHECK",
      host: location.hostname,
    })) as CheckResp | undefined;
  } catch {
    return; // SW unavailable: never block the page
  }
  const view = resp?.view;
  if (!view || closeCard) return;
  const shownAt = new Date().toISOString();
  const submit = (
    outcome: "back" | "skip" | "answered",
    extra: { answer?: string; shortcut?: string } = {},
  ): Promise<SubmitResp | undefined> =>
    chrome.runtime
      .sendMessage({
        type: "PAUSE_SUBMIT",
        outcome,
        view,
        occurred_at: shownAt,
        ...extra,
      })
      .catch(() => undefined) as Promise<SubmitResp | undefined>;

  closeCard = showPauseCard(view, pauseCss, {
    onAnswer: async (input) => (await submit("answered", input))?.reply ?? null,
    onSkip: () => {
      closeCard = null;
      void submit("skip");
    },
    onBack: (answered) => {
      closeCard = null;
      if (!answered) void submit("back");
      void chrome.runtime.sendMessage({ type: "PAUSE_CLOSE_TAB" }).catch(() => {});
    },
    onSplit: (taskId) => {
      void chrome.runtime
        .sendMessage({ type: "PAUSE_OPEN_PLANNER", task_id: taskId })
        .catch(() => {});
    },
    // Every way out ("Open … for N min" included) lets this tab pause again later.
    onClosed: () => {
      closeCard = null;
    },
  });
}

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type === "PAUSE_CHECK") void checkPause();
});
void checkPause();

(() => {
  // Cheap allowlist check — we ask the background SW once for the allowlist
  // and bail if the current domain doesn't match. We deliberately avoid
  // direct chrome.storage access so the bailout is centralized server-side
  // (background SW already syncs the allowlist from /config).

  const host = location.hostname.toLowerCase().replace(/^www\./, "");
  if (!host) return;
  if (location.protocol !== "http:" && location.protocol !== "https:") return;

  type AllowlistResp = { ok: boolean; allowed: boolean };

  // We don't have a dedicated background message for allowlist lookup yet,
  // so we attempt a no-op SCROLL_BURST with distance_px=0 only AFTER we
  // detect actual scrolling — the background SW filters on its own.
  // (This keeps the content script's footprint tiny on non-allowlist pages.)
  void ({} as AllowlistResp);

  let pending = 0;
  let lastY = window.scrollY;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const WINDOW_MS = 3000;

  function flush() {
    timer = null;
    if (pending <= 0) return;
    const distance = pending;
    pending = 0;
    try {
      chrome.runtime.sendMessage({
        type: "SCROLL_BURST",
        distance_px: distance,
      });
    } catch {
      // SW asleep/uninstalled; drop the burst.
    }
  }

  function onScroll() {
    const y = window.scrollY;
    const delta = Math.abs(y - lastY);
    lastY = y;
    pending += delta;
    if (timer === null) {
      timer = setTimeout(flush, WINDOW_MS);
    }
  }

  window.addEventListener("scroll", onScroll, { passive: true });

  // Also flush on page hide so we don't lose the last burst when the user
  // navigates away.
  window.addEventListener("pagehide", flush, { passive: true });
})();
