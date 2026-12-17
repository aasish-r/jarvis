// Keeping the weeks: locked on this device with a code only the person holds, then kept on our server.
// The code, a QR and a link open the same weeks anywhere. Nothing here can reset a lost code.

import { useMemo, useState } from "react";
import { CODE_PROBLEM, checkCode, type KeepStatus, qr, qrPath, WARNING_TEXT } from "vault";
import { Button } from "../ui/Button.tsx";
import { Field } from "../ui/Field.tsx";
import { Sheet } from "../ui/Sheet.tsx";

export type KeepView =
  | { kind: "off"; error?: string }
  | { kind: "join"; code: string; error?: string }
  | { kind: "busy"; words: string }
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

export function KeepPanel({
  view,
  canMake,
  onMake,
  onOpen,
  onJoin,
  onClose,
  onClearWarning,
}: {
  view: KeepView;
  /** An invite came with the link: a new keep can be made. */
  canMake: boolean;
  onMake: () => void;
  onOpen: (code: string) => void;
  onJoin: (yes: boolean) => void;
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
  if (view.kind === "join")
    return (
      <Sheet title="Open the kept weeks here?">
        <p>What’s already on this device joins them, and both stay in step from now on.</p>
        {view.error && (
          <p className="say-error" role="alert">
            {view.error}
          </p>
        )}
        <div className="j-sheet__actions">
          <Button look="solid" wide onClick={() => onJoin(true)}>
            Open them
          </Button>
          <Button onClick={() => onJoin(false)}>Not now</Button>
        </div>
      </Sheet>
    );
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
  return <Off error={view.error} canMake={canMake} onMake={onMake} onOpen={onOpen} onClose={onClose} />;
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
