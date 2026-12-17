// The copy that would leave: the sentence and the titles of the person's wants, masked in one session so the same
// name gets the same placeholder in both. Want ids leave as short stand-ins ("w1"), never the stored ids.
import type { Item } from "days";
import { type Choices, type HiddenValue, masker, unmask } from "masking";
import type { ReadReply, ReadRequest, Segment } from "./types.ts";
import { MAX_WANTS } from "./wire.ts";

export interface Hidden {
  /** The sentence as it would leave, stretch by stretch, for the screen. */
  segments: Segment[];
  /** Everything that would leave except the invite code and today's date. */
  body: Pick<ReadRequest, "text" | "wants">;
  /** Placeholders back to real values, in a reply's titles and amounts. Null if the reply holds one we never sent. */
  restore: (reply: ReadReply) => ReadReply | null;
  /** Placeholder to real value. Device only. */
  values: Map<string, HiddenValue>;
  /** Stand-in id ("w1") to the person's own want id. */
  wantIds: Map<string, string>;
}

/**
 * The wants whose titles may go with a sentence, so Claude can link to them: only what the person typed or placed by
 * hand (no basis, or a basis of kind "said"), and only wants, not payments or balances. Nothing read from mail, a
 * calendar or a file ever goes: promise 1.
 */
export const wantsOf = (items: readonly Item[]): Item[] =>
  items
    .filter(
      (i) =>
        (!i.basis || (i.basis.kind === "said" && !i.basis.born && !i.basis.ref)) &&
        i.of === null &&
        !i.have &&
        i.amount === undefined,
    )
    .slice(0, MAX_WANTS);

/**
 * Mask a sentence for sending. `choices.hidden` are words the person tapped to hide; `choices.shown` are names or
 * places they tapped to show. Amounts, numbers, contacts and codes are always hidden.
 */
export function hide(text: string, items: readonly Item[], choices: Choices = {}): Hidden {
  const m = masker(choices);
  const sentence = m.mask(text);
  const wantIds = new Map<string, string>();
  const wants = wantsOf(items).map((w, i) => {
    const id = `w${i + 1}`;
    wantIds.set(id, w.id);
    return { id, title: m.mask(w.title).text };
  });
  const restore = (reply: ReadReply): ReadReply | null => {
    const out: ReadReply = { items: [] };
    for (const it of reply.items) {
      const title = unmask(it.title, m.values);
      const amount = it.amount === null ? null : unmask(it.amount, m.values);
      if (title === null || (it.amount !== null && amount === null)) return null;
      out.items.push({ ...it, title, amount, of: it.of ? (wantIds.get(it.of) ?? it.of) : null });
    }
    return out;
  };
  return { segments: sentence.segments, body: { text: sentence.text, wants }, restore, values: m.values, wantIds };
}
