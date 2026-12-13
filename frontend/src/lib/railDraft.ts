/**
 * Put words into the Jarvis box from anywhere on the page (the Money "Name it"
 * card puts "5 payments · Sat 12 Dec evening" there). The rail listens; outside
 * the shell nothing does, so the call is harmless.
 */
const EVENT = "jarvis:rail-draft";

export function seedRailDraft(text: string): void {
  window.dispatchEvent(new CustomEvent<string>(EVENT, { detail: text }));
}

/** Subscribe the rail's composer to seeded drafts; returns the unsubscribe. */
export function listenForRailDraft(
  onDraft: (text: string) => void,
): () => void {
  const handler = (event: Event) => {
    const text = (event as CustomEvent<string>).detail;
    if (typeof text === "string") onDraft(text);
  };
  window.addEventListener(EVENT, handler);
  return () => window.removeEventListener(EVENT, handler);
}
