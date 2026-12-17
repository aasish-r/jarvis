// Keeping the weeks: locked on this device with a code only the person holds, then kept on our server.
// The code, a QR and a link open the same weeks anywhere. Nothing here can reset a lost code.
//
// A link or a typed code never opens weeks by itself: what is inside is shown first, and the person says whether
// they are theirs. This device's own things go along only if the person chooses it, and a keep this device
// already has is never replaced without its code on screen.

import { useId, useMemo, useState } from "react";
import { CODE_PROBLEM, checkCode, type KeepStatus, qr, qrPath, WARNING_TEXT } from "vault";
import { Button } from "../ui/Button.tsx";
import { Chip } from "../ui/Chip.tsx";
import { Field } from "../ui/Field.tsx";
import { Sheet } from "../ui/Sheet.tsx";

export type KeepView =
  | { kind: "off"; error?: string }
  | { kind: "busy"; words: string }
  /** A link or code that didn't open, and why. */
  | { kind: "failed"; words: string }
  /**
   * What a link or code holds, before anything joins: how many things and when they last changed. `mine`: things on
   * this device now. `own`: the code of a different keep this device already has.
   */
  | {
      kind: "look";
      code: string;
      things: number;
      /** The first few names in them, so the person can tell whether these are theirs. */
      titles: string[];
      changedAt: number | null;
      mine: number;
      own: string | null;
    }
  | { kind: "on"; code: string; link: string; status: KeepStatus };

function ago(ms: number | null): string {
  if (ms == null) return "not yet";
  const s = Math.round((Date.now() - ms) / 1000);
  if (s < 45) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 24 ? `${h} h ago` : new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** "today", "yesterday", "on 12 Dec". */
function changedWords(ms: number | null): string {
  if (ms == null) return "";
  const d = new Date(ms);
  const day = (x: Date) => x.toDateString();
  const now = new Date();
  if (day(d) === day(now)) return ", last changed today";
  if (day(d) === day(new Date(now.getTime() - 86_400_000))) return ", last changed yesterday";
  return `, last changed ${d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`;
}

const things = (n: number) => (n === 1 ? "1 thing" : `${n} things`);

/** A code in groups of four, as it is written down. */
/** A code in fours, for reading aloud or writing down; any dashes it came with are dropped first. */
const bare = (code: string) => code.replace(/[^0-9A-Za-z]/g, "");
const grouped = (code: string) =>
  bare(code)
    .match(/.{1,4}/g)
    ?.join(" ") ?? code;

export function KeepPanel({
  view,
  canMake,
  onMake,
  onLook,
  onOpen,
  onSaveCopy,
  onClose,
  onClearWarning,
}: {
  view: KeepView;
  /** An invite came with the link: a new keep can be made. */
  canMake: boolean;
  onMake: () => void;
  /** A typed code: look inside first. */
  onLook: (code: string) => void;
  /** These are the person's weeks: open them here, with this device's own things or without. */
  onOpen: (code: string, bring: boolean) => void;
  onSaveCopy: () => void;
  onClose: () => void;
  onClearWarning: () => void;
}) {
  if (view.kind === "busy")
    return (
      <Sheet title={view.words} live>
        <div className="progress progress--busy" aria-hidden="true">
          <span />
        </div>
      </Sheet>
    );
  if (view.kind === "failed")
    return (
      <Sheet title="That didn’t open">
        <p role="alert">{view.words}</p>
        <div className="j-sheet__actions">
          <Button look="solid" wide onClick={onClose}>
            Close
          </Button>
        </div>
      </Sheet>
    );
  if (view.kind === "look") return <Look view={view} onOpen={onOpen} onSaveCopy={onSaveCopy} onClose={onClose} />;
  if (view.kind === "on" && view.status.warning === "missing")
    return (
      <Sheet title="This keep is gone">
        <p>{WARNING_TEXT.missing}</p>
        <p className="try-quiet">Perhaps it was deleted from another device. The old code opens nothing now.</p>
        <div className="j-sheet__actions">
          {canMake && (
            <Button look="solid" wide onClick={onMake}>
              Keep them again
            </Button>
          )}
          <Button wide={!canMake} onClick={onClose}>
            Close
          </Button>
        </div>
      </Sheet>
    );
  if (view.kind === "on") return <Kept view={view} onClose={onClose} onClearWarning={onClearWarning} />;
  return <Off error={view.error} canMake={canMake} onMake={onMake} onOpen={onLook} onClose={onClose} />;
}

/** What a link holds, and the one question: are these yours? */
function Look({
  view,
  onOpen,
  onSaveCopy,
  onClose,
}: {
  view: Extract<KeepView, { kind: "look" }>;
  onOpen: (code: string, bring: boolean) => void;
  onSaveCopy: () => void;
  onClose: () => void;
}) {
  const [bring, setBring] = useState(false);
  const id = useId();
  return (
    <Sheet title="Are these yours?" aria-describedby={id}>
      {view.things ? (
        <div id={id}>
          <p className="keep-look">{`Weeks with ${things(view.things)}${changedWords(view.changedAt)}:`}</p>
          <ul className="keep-titles">
            {view.titles.map((t, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: names can repeat; the order is the keep's
              <li key={i}>{t}</li>
            ))}
            {view.things > view.titles.length && (
              <li className="try-quiet">And {view.things - view.titles.length} more.</li>
            )}
          </ul>
        </div>
      ) : (
        <p className="keep-look keep-empty" id={id}>
          Nothing is in these weeks yet. Only open them if you made them.
        </p>
      )}
      <p className="try-quiet">Whoever has this link sees everything in them, and anything added.</p>
      {view.own && (
        <div className="keep-other">
          <p>
            This device keeps its own weeks under another code. Write it down first, or they can’t be opened here again:
          </p>
          <p className="keep-code">
            <span aria-hidden="true">{grouped(view.own)}</span>
            <span className="j-hidden">{`Its code: ${bare(view.own).split("").join(" ")}`}</span>
          </p>
        </div>
      )}
      {view.mine > 0 && (
        <div className="keep-bring">
          <Chip pressed={bring} onClick={() => setBring((b) => !b)}>
            {`Bring my ${things(view.mine)} too`}
          </Chip>
          {bring ? (
            <p className="try-quiet">Whoever has the link will see them too.</p>
          ) : view.own ? (
            <p className="try-quiet">
              {view.mine === 1 ? "Your 1 thing here stays" : `Your ${things(view.mine)} here stay`} in your own keep.
            </p>
          ) : (
            <p className="try-quiet">
              Your {things(view.mine)} here will be replaced.{" "}
              <Button look="quiet" className="keep-save" onClick={onSaveCopy}>
                Save a copy first
              </Button>
            </p>
          )}
        </div>
      )}
      <div className="j-sheet__actions">
        <Button look="solid" wide onClick={() => onOpen(view.code, bring)}>
          Yes, open them
        </Button>
        <Button onClick={onClose}>No</Button>
      </div>
    </Sheet>
  );
}

function Off({
  error,
  canMake,
  onMake,
  onOpen,
  onClose,
}: {
  error?: string;
  canMake: boolean;
  onMake: () => void;
  onOpen: (code: string) => void;
  onClose: () => void;
}) {
  const [typing, setTyping] = useState(false);
  const [code, setCode] = useState("");
  const check = code.trim() ? checkCode(code) : null;
  return (
    <Sheet title="Keep these weeks">
      <ul className="truths">
        <li>They’re locked on this device with a code only you hold, then kept on our server.</li>
        <li>We can’t read them, and we can’t reset a lost code.</li>
        <li>Open the code on another device and the same weeks are there.</li>
      </ul>
      {error && (
        <p className="say-error" role="alert">
          {error}
        </p>
      )}
      {!canMake && <p className="try-quiet">Making a keep needs an invite link for now.</p>}
      {typing ? (
        <form
          className="keep-open"
          onSubmit={(e) => {
            e.preventDefault();
            if (check?.ok) onOpen(check.code);
          }}
        >
          <Field
            label="Your code"
            className="keep-code-field"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            value={code}
            hint={
              check && !check.ok && code.replace(/[^0-9a-z]/gi, "").length >= 36 ? CODE_PROBLEM[check.why] : undefined
            }
            onChange={(e) => setCode(e.currentTarget.value)}
          />
          <Button type="submit" look="solid" disabled={!check?.ok}>
            Open
          </Button>
        </form>
      ) : null}
      {!typing && (
        <div className="j-sheet__actions">
          {canMake && (
            <Button look="solid" wide onClick={onMake}>
              Keep them
            </Button>
          )}
          <Button wide={!canMake} onClick={() => setTyping(true)}>
            I have a code
          </Button>
        </div>
      )}
      <Button look="quiet" className="keep-close" onClick={onClose}>
        Close
      </Button>
      <p className="try-quiet">A keep nobody opens for 12 months is deleted.</p>
    </Sheet>
  );
}

function Kept({
  view,
  onClose,
  onClearWarning,
}: {
  view: Extract<KeepView, { kind: "on" }>;
  onClose: () => void;
  onClearWarning: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [showCode, setShowCode] = useState(false);
  const path = useMemo(() => qrPath(qr(view.link)), [view.link]);
  const s = view.status;
  return (
    <Sheet title="Your weeks are kept">
      <p className="keep-status" aria-live="polite">
        {s.offline
          ? `Offline. ${s.waiting ? `${s.waiting} change${s.waiting === 1 ? "" : "s"} will go` : "Changes will go"} when you’re back.`
          : s.waiting
            ? "Locking and sending…"
            : `In step, ${ago(s.synced)}.`}
      </p>
      {s.warning && (
        <div className="keep-warning" role="alert">
          <p>{WARNING_TEXT[s.warning]}</p>
          <Button look="quiet" onClick={onClearWarning}>
            OK
          </Button>
        </div>
      )}
      <p>To open them on another device, scan this or open the link there.</p>
      <div className="keep-qr">
        <svg viewBox={`0 0 ${path.size} ${path.size}`} role="img" aria-label="QR code of the link to your weeks">
          <path d={path.d} />
        </svg>
      </div>
      <div className="j-row">
        <Button
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(view.link);
              setCopied(true);
              setTimeout(() => setCopied(false), 2000);
            } catch {
              setShowCode(true);
            }
          }}
        >
          {copied ? "Copied" : "Copy the link"}
        </Button>
        <Button look="quiet" aria-expanded={showCode} onClick={() => setShowCode((x) => !x)}>
          {showCode ? "Hide the code" : "Show the code"}
        </Button>
      </div>
      {showCode && (
        <p className="keep-code">
          <span aria-hidden="true">{view.code}</span>
          <span className="j-hidden">{`Your code: ${view.code.split("").join(" ")}`}</span>
        </p>
      )}
      <p className="try-quiet">
        Anyone with this code or link can open your weeks, so save it somewhere private. If it’s lost, nobody can bring
        it back.
      </p>
      <div className="j-sheet__actions">
        <Button look="solid" wide onClick={onClose}>
          Done
        </Button>
      </div>
    </Sheet>
  );
}
