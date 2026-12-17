// Keeping weeks safe and opening them on a second device. The key is made on the device and never sent.
// The server holds locked records and can neither read them nor reset a lost key.
import type { Item } from "days";

/** What a person saves or scans: 160 random bits and a checksum, as nine groups of four (`7K3M-QX9P-…`). It opens everything, so it is shown with care. */
export type KeepCode = string;

/** One locked record as the server sees it. Nothing else about an item is visible. */
export interface LockedRecord {
  /** Random-looking, the same on every device for one item, unrelated to the item id or any mail ref. */
  id: string;
  seq: number;
  /** A hint for the server only. Devices trust what the locked body says. */
  gone: boolean;
  /** base64url of the locked record, padded to a fixed step so size says little. */
  body: string;
}

/** The result of reading a typed or pasted code. */
export type CodeCheck = { ok: true; code: KeepCode } | { ok: false; why: "short" | "long" | "letter" | "typo" };

/** Something the person should know after a sync. Each has plain words in `WARNING_TEXT`. */
export type KeepWarning =
  /** A record failed to open: changed, moved to another item, or from another keep. It was ignored. */
  | "changed-on-server"
  /** The server showed an older copy than this device had already seen. The newer one was kept. */
  | "older-copy"
  /** The keep is at its limit. The newest changes stay on this device only. */
  | "full"
  /** One item is too big to keep. It stays on this device. */
  | "too-big"
  /** The keep is no longer on the server, perhaps forgotten from another device. Everything here stays. */
  | "missing"
  /** A record opened but what was inside isn't an item this app can show. It was left out. */
  | "unreadable"
  /** Another keep was opened in this browser, in another tab. This one stopped syncing here. */
  | "elsewhere";

export interface KeepStatus {
  /** When the last sync finished, ms since epoch. Null: never on this device. */
  synced: number | null;
  /** Changes on this device the server doesn't have yet. */
  waiting: number;
  /** The last sync couldn't reach the server. Nothing was lost; it goes next time. */
  offline: boolean;
  warning: KeepWarning | null;
  /** Opened, but its list hasn't come down yet: what `sync` returned isn't the keep's list, so don't show it as that. */
  joining: boolean;
}

export interface Keep {
  readonly code: KeepCode;
  /** Made on this device, or opened from a code that someone else may hold too. Unset on keeps older than this. */
  readonly from?: "made" | "link";
  /**
   * Send what changed here and fetch what changed elsewhere. Last edit wins per item.
   * Give it every item the device has; use what it returns as the new list. Never throws for a bad
   * network: the change waits and `status().offline` says so.
   */
  sync(items: Item[]): Promise<Item[]>;
  /** Remove every record from the server and this device's memory of the keep. Needs the key, so a stranger can't do it. */
  forget(): Promise<void>;
  status(): KeepStatus;
  /** The person has read the warning. "changed-on-server" and "older-copy" stay until then. */
  clearWarning(): void;
}

/** Where a device remembers its code and what it has synced. Strings in, strings out. */
export interface KeepStore {
  get(key: string): Promise<string | null> | string | null;
  set(key: string, value: string): Promise<void> | void;
  remove(key: string): Promise<void> | void;
}

export interface KeepOptions {
  fetch: typeof fetch;
  store: KeepStore;
  /** Where the API is, without a trailing slash. Default: the page's own origin. */
  base?: string;
  /** For tests: the clock. */
  now?: () => number;
  /** For tests: ms before the first retry of a failed request. Default 400. */
  pause?: number;
}

/** Why opening or making a keep failed. `kind` decides the words; the message is never shown. */
export type KeepFailure =
  | "code"
  | "invite"
  | "unknown"
  | "offline"
  | "clock"
  | "busy"
  /** This invite has made all the keeps it may today. */
  | "today"
  | "server"
  | "replace";
