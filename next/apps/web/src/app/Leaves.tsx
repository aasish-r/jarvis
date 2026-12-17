// "What leaves this device": a short true list, built from what the app really did, then the three things a
// person can do with everything: save a copy, open a copy, delete it all.
import { useRef, useState } from "react";
import { Button } from "../ui/Button.tsx";
import { Sheet } from "../ui/Sheet.tsx";
import { dayWords } from "../weeks/words.ts";
import type { Brought, Sent } from "./saved.ts";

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
      {sent.wants.length > 0 && <p className="try-quiet">With the names of your wants: {sent.wants.join(", ")}.</p>}
    </div>
  );
}

export function LeavesPanel({
  sent,
  brought,
  kept,
  items,
  onSave,
  onOpen,
  onDelete,
  onClose,
}: {
  sent: Sent[];
  brought: Brought[];
  kept: boolean;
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
  const google = brought.some((b) => b.from === "google");
  const files = brought.some((b) => b.from === "file");

  return (
    <Sheet title="What leaves this device">
      <ul className="leaves">
        <li>
          {sent.length ? (
            <>
              <b>
                {sent.length === 1 ? "One sentence" : `${sent.length} sentences`} went to Claude, covered as you saw
                {sent.length === 1 ? " it" : " them"}.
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
                  </div>
                ))}
            </>
          ) : (
            <b>Nothing you typed has gone to Claude.</b>
          )}
          <span className="try-quiet"> Typing is read here first. Claude is asked only when you press Ask Claude.</span>
        </li>
        <li>
          {kept ? (
            <b>Your weeks are kept on our server, locked. We can’t read them.</b>
          ) : (
            <b>Nothing of yours is kept on our server.</b>
          )}
        </li>
        {(google || files) && (
          <li>
            <b>
              {google ? "Mail and calendar came from Google" : "Files you dropped were read"} into this browser only.
            </b>{" "}
            <span className="try-quiet">Nothing from them was sent on. Only facts were kept, never messages.</span>
          </li>
        )}
        <li>
          <b>Nothing else.</b>{" "}
          <span className="try-quiet">
            No tracking, no logs of what you write. Asking Claude counts against your invite’s daily limit; that count
            is all the server keeps about it.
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
