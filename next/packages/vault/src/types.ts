// Keeping weeks safe and opening them on a second device. The key is made on the device and never sent.
// The server holds locked records and can neither read them nor reset a lost key.
import type { Item } from "days";

/** What a person saves or scans: 128+ random bits with a checksum. It opens everything, so it is shown with care. */
export type KeepCode = string;

/** One locked record as the server sees it. Nothing else about an item is visible. */
export interface LockedRecord {
  id: string;
  seq: number;
  gone: boolean;
  /** base64url of nonce + ciphertext, padded to a fixed step so size says little. */
  body: string;
}

export interface Keep {
  code: KeepCode;
  /** Send what changed here and fetch what changed elsewhere. Last write wins per item. */
  sync(items: Item[]): Promise<Item[]>;
  /** Remove every record from the server. Needs the key, so a stranger can't do it. */
  forget(): Promise<void>;
}
