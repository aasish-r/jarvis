/** Capture helpers (#330): the quiet markers the OAuth redirect leaves behind. */

/** Read the Gmail callback marker the finance OAuth redirect leaves on `/money`. */
export function readGmailCallbackNotice(): string | null {
  if (typeof window === "undefined") return null;
  const result = new URLSearchParams(window.location.search).get("gmail");
  if (result === "connected") {
    return "Gmail connected. The next sync will pick up labelled alerts.";
  }
  if (result === "error") return "Gmail wasn't connected. Nothing changed.";
  return null;
}
