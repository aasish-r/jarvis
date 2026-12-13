/**
 * A page puts text into the Conversation's composer (the box under the rail)
 * without sending it: the Journal's Discuss does this with a reference to a
 * note. One pending seed at a time. The composer takes it when it mounts or
 * as soon as one arrives, so it works while the rail is collapsed or a Drawer
 * has not opened yet.
 */
let pending: string | null = null;
const listeners = new Set<() => void>();

export function seedComposer(text: string): void {
  pending = text;
  listeners.forEach((listener) => listener());
}

/** The waiting seed, once; `null` when there is none. */
export function takeComposerSeed(): string | null {
  const text = pending;
  pending = null;
  return text;
}

export function onComposerSeed(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
