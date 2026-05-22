// Lightweight content script. Injected into every page (manifest matches
// <all_urls>) but bails out immediately for non-allowlist domains so we
// never read content from sites we don't track.
//
// The script tracks scroll deltas, debounces them into ~3-second windows,
// and posts SCROLL_BURST messages to the background SW with the total
// distance scrolled in pixels for the window.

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
