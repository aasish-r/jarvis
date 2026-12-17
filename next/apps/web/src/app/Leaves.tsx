// "What leaves this device": a short true list, built from what the app really did (every send, recorded as
// it left, with what came of it; the keep; what was read from Google or files), then the three things a
// person can do with everything: save a copy, open a copy, delete it all.
import { Fragment, useRef, useState } from "react";
import { Button } from "../ui/Button.tsx";
import { Sheet } from "../ui/Sheet.tsx";
import { dayWords } from "../weeks/words.ts";
import type { Brought, Outcome, Sent } from "./saved.ts";

const OUTCOME: Record<Outcome, string> = {
  waiting: "No answer came while the page was open.",
  used: "Claude answered; it’s in your weeks.",
  nothing: "Claude found nothing to add.",
  unused: "Claude answered, but I didn’t use it.",
  stopped: "Our server stopped it. Claude didn’t see it.",
  lost: "No answer came back.",
};

const count = (n: number, one: string, many = `${one}s`) => `${n === 1 ? "one" : n} ${n === 1 ? one : many}`;

/** "Mail from Google, read here on 12 Dec: 40 mails looked at." Built from each time something was read. */
function broughtWords(brought: Brought[]): string[] {
  const out: string[] = [];
  const google = brought.filter((b) => b.from === "google");
  const files = brought.filter((b) => b.from === "file");
  const last = (bs: Brought[]) =>
    dayWords(
      bs
        .map((b) => b.on)
        .sort()
        .at(-1) as string,
    );
  if (google.length) {
    const looked = google.reduce((n, b) => n + b.looked, 0);
    out.push(
      `Mail and calendar from Google, read in this browser (last ${last(google)})${looked ? `: ${count(looked, "mail")} looked at` : ""}.`,
    );
  }
  if (files.length)
    out.push(
      `${files.length === 1 ? "A file" : `${files.length} files`} you brought in, read in this browser (last ${last(files)}).`,
    );
  return out;
}

const COVERED: Record<string, string> = {
  AMT: "amount",
  NUM: "number",
  CONTACT: "contact",
  SECRET: "code", // pragma: allowlist secret
  NAME: "name",
  PLACE: "place",
  HIDDEN: "covered",
};

/** A want's name as it left: covered words shown the way the sentence shows them, never as raw placeholders. */
export function CoveredText({ text }: { text: string }) {
  const parts = text.split(/\[\[(AMT|NUM|CONTACT|SECRET|NAME|PLACE|HIDDEN)\d{1,3}\]\]/);
  return (
    <>
      {parts.map((p, i) =>
        i % 2 ? (
          // biome-ignore lint/suspicious/noArrayIndexKey: pieces are positional
          <span key={i} className="say-cover">
            {COVERED[p] ?? "covered"}
          </span>
        ) : (
          // biome-ignore lint/suspicious/noArrayIndexKey: pieces are positional
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </>
  );
}

export function SentCopy({ sent }: { sent: Sent }) {
  return (
    <div className="sent">
      <p className="sent-text">
        {sent.segments.map((s, i) =>
          s.hidden ? (
            // biome-ignore lint/suspicious/noArrayIndexKey: segments are positional
            <span key={i} className="say-cover" title={s.text}>
              {s.why === "you" || !s.why ? "covered" : s.why === "secret" ? "code" : s.why}
            </span>
          ) : (
            // biome-ignore lint/suspicious/noArrayIndexKey: segments are positional
            <span key={i}>{s.text}</span>
          ),
        )}
      </p>
      <p className="try-quiet">
        {`With the date, ${dayWords(sent.on)}`}
        {sent.wants.length > 0 ? ", and the names of your wants: " : "."}
        {sent.wants.map((w, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: a list, in the order it left
          <Fragment key={i}>
            {i > 0 && ", "}
            <CoveredText text={w} />
          </Fragment>
        ))}
        {sent.wants.length > 0 && "."}
      </p>
    </div>
  );
}

export function LeavesPanel({
  sent,
  brought,
  kept,
  keptFrom,
  claude,
  amounts,
  items,
  onSave,
  onOpen,
  onDelete,
  onClose,
}: {
  sent: Sent[];
  brought: Brought[];
  kept: boolean;
  /** How this device came to the keep: made here, or opened from someone's link. */
  keptFrom?: "made" | "link";
  /** Claude can be asked from here. */
  claude: boolean;
  /** The person has amounts in their weeks. */
  amounts: boolean;
  items: number;
  onSave: () => void;
  onOpen: (file: File) => void;
  onDelete: () => Promise<string | null>;
  onClose: () => void;
}) {
  const file = useRef<HTMLInputElement>(null);
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const read = broughtWords(brought);

  return (
    <Sheet title="What leaves this device">
      <ul className="leaves">
        <li>
          {sent.length ? (
            <>
              <b>
                {sent.length === 1 ? "One sentence" : `${sent.length} sentences`} left for Claude, covered as you saw{" "}
                {sent.length === 1 ? "it" : "them"}.
              </b>{" "}
              <Button look="quiet" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
                {open ? "Hide" : "See exactly what"}
              </Button>
              {open &&
                sent.map((s, i) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: a log, in order
                  <div key={i} className="leaves-sent">
                    <small>{dayWords(s.on)}</small>
                    <SentCopy sent={s} />
                    <p className="try-quiet">{OUTCOME[s.outcome ?? "used"]}</p>
                  </div>
                ))}
            </>
          ) : (
            <b>Nothing you typed has gone to Claude.</b>
          )}
          <span className="try-quiet">
            {claude
              ? " Typing is read here first. Claude is asked only when you press Ask Claude."
              : " Typing is read on this device. Claude can’t be asked from here."}
          </span>
        </li>
        <li>
          {kept ? (
            <b>Your weeks are kept on our server, locked. We can’t read them.</b>
          ) : (
            <b>Nothing of yours is kept on our server.</b>
          )}
          <span className="try-quiet">
            {kept
              ? keptFrom === "link"
                ? " Anyone with the code or link can, and whoever sent you the link has it."
                : " Anyone with the code or link can, so keep it private."
              : ""}
            {amounts ? (kept ? " Amounts too: locked before they leave." : " Amounts stay on this device.") : ""}
          </span>
        </li>
        {read.map((r) => (
          <li key={r}>
            <b>{r}</b>{" "}
            <span className="try-quiet">
              {kept
                ? "Only facts were kept, never messages. They’re kept with your weeks, locked."
                : "Only facts were kept, never messages, on this device. None of it was sent on."}
            </span>
          </li>
        ))}
        <li>
          <b>Nothing else.</b>{" "}
          <span className="try-quiet">
            No tracking, and nothing you write is logged. Our server only counts asks and keeps per invite.
          </span>
        </li>
      </ul>
      <div className="j-row">
        <Button onClick={onSave} disabled={items === 0}>
          Save a copy
        </Button>
        <Button onClick={() => file.current?.click()}>Open a copy</Button>
        <input
          ref={file}
          type="file"
          accept=".json,application/json"
          hidden
          onChange={(e) => {
            const f = e.currentTarget.files?.[0];
            if (f) onOpen(f);
            e.currentTarget.value = "";
          }}
        />
      </div>
      <p className="try-quiet">A saved copy isn’t locked. Keep it somewhere private.</p>
      {sure ? (
        <div className="delete-sure" role="alertdialog" aria-labelledby="delete-q">
          <p id="delete-q">
            <b>Delete your weeks from this browser{kept ? " and from our server" : ""}? This can’t be undone.</b>
          </p>
          {error && (
            <p className="say-error" role="alert">
              {error}
            </p>
          )}
          <div className="j-row">
            <Button
              look="solid"
              className="delete-yes"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                setError(await onDelete());
                setBusy(false);
              }}
            >
              {busy ? "Deleting…" : "Delete everything"}
            </Button>
            <Button onClick={() => setSure(false)}>Keep it</Button>
          </div>
        </div>
      ) : (
        <Button look="quiet" className="delete-ask" onClick={() => setSure(true)}>
          Delete everything
        </Button>
      )}
      <div className="j-sheet__actions">
        <Button look="solid" wide onClick={onClose}>
          Done
        </Button>
      </div>
    </Sheet>
  );
}
