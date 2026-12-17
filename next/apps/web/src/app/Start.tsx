// Starting: what do you want, when, and what else is coming. Each is one short step on the real weeks,
// never a wall of text. The say box under each step is where the answer goes.
import { type Day, type Item, iso, monday, num } from "days";
import { useId } from "react";
import { Block } from "../ui/Block.tsx";
import { Button } from "../ui/Button.tsx";
import { Chip } from "../ui/Chip.tsx";
import { Field } from "../ui/Field.tsx";
import { hueOf } from "../ui/hue.ts";
import { Sheet } from "../ui/Sheet.tsx";
import { short } from "../weeks/words.ts";

/** Examples that read on the device as they are, dated from today so they never go stale. */
export function examples(today: Day): string[] {
  const m = monday(num(today));
  /** Day `d` (0 = Monday) of the week `w` weeks from now, as "21 Feb". */
  const at = (w: number, d: number) => short(iso(m + w * 7 + d));
  return [
    `Half marathon on ${at(9, 6)}, long runs on Saturdays`,
    `Maybe a trip to the hills ${at(5, 4)} to ${at(5, 6)}, 30k`,
    "Gym 3x a week",
    "Learn the guitar",
  ];
}

export function WantStep({
  today,
  headingId,
  onExample,
}: {
  today: Day;
  headingId: string;
  onExample: (text: string) => void;
}) {
  return (
    <Sheet>
      <h2 className="j-sheet__title" id={headingId}>
        What do you want?
      </h2>
      <p className="try-quiet">A race, a trip, a project, a habit. Type it below, in your own words.</p>
      <fieldset className="start-examples">
        <legend className="j-hidden">Examples</legend>
        {examples(today).map((e) => (
          <Chip key={e} onClick={() => onExample(e)}>
            {e}
          </Chip>
        ))}
      </fieldset>
      <p className="start-promise">It’s read on this device. Nothing leaves unless you say so.</p>
    </Sheet>
  );
}

/**
 * "When?" on the real weeks: tap a day, pick a date further out, or leave it for now. `unread`: the device couldn't
 * read the words and Claude can't be asked, so the name is the person's words, ready to change.
 */
export function WhenPanel({
  item,
  today,
  unread,
  onRename,
  onDay,
  onNotYet,
}: {
  item: Item;
  today: Day;
  unread?: boolean;
  onRename: (title: string) => void;
  onDay: (day: Day) => void;
  onNotYet: () => void;
}) {
  const id = useId();
  const rename = (v: string) => {
    const t = v.trim().slice(0, 80);
    if (t && t !== item.title) onRename(t);
  };
  return (
    <Sheet>
      {unread ? (
        <>
          <h2 className="j-sheet__title" id={id}>
            I couldn’t place that. Put it on a day yourself?
          </h2>
          <Field
            label="Name"
            className="when-name"
            defaultValue={item.title}
            onBlur={(e) => rename(e.currentTarget.value)}
            onKeyDown={(e) => e.key === "Enter" && rename(e.currentTarget.value)}
          />
        </>
      ) : (
        <div className="when-head">
          <Block hue={hueOf(item)} size="s">
            {item.title}
          </Block>
          <h2 className="j-sheet__title" id={id}>
            When?
          </h2>
        </div>
      )}
      <p className="try-quiet">Tap a day in your weeks.</p>
      <Field
        label="Or a date further out"
        type="date"
        min={today}
        onChange={(e) => {
          const v = e.currentTarget.value;
          if (/^\d{4}-\d{2}-\d{2}$/.test(v) && v >= today) onDay(v);
        }}
      />
      <div className="j-sheet__actions">
        <Button wide onClick={onNotYet}>
          Not sure yet
        </Button>
      </div>
    </Sheet>
  );
}

export function BringPanel({
  google,
  first,
  onSay,
  onGoogle,
  onFile,
  onDone,
}: {
  google: boolean;
  first: boolean;
  onSay: () => void;
  onGoogle: () => void;
  onFile: () => void;
  onDone: () => void;
}) {
  return (
    <Sheet>
      <h2 className="j-sheet__title">What else is coming?</h2>
      <p className="try-quiet">Plans, trips, bills. The more I know, the more a yes can show.</p>
      <div className="bring" data-n={google ? 3 : 2}>
        <button type="button" className="bring-way" onClick={onSay}>
          <BringIcon kind="say" />
          <b>Say it</b>
          <span>Type or paste it below</span>
        </button>
        {google && (
          <button type="button" className="bring-way" onClick={onGoogle}>
            <BringIcon kind="google" />
            <b>Connect Google</b>
            <span>Mail and calendar, read in this browser</span>
          </button>
        )}
        <button type="button" className="bring-way" onClick={onFile}>
          <BringIcon kind="file" />
          <b>Drop a file</b>
          <span>A calendar, a bank statement or saved mail</span>
        </button>
      </div>
      <Button look="quiet" onClick={onDone}>
        {first ? "That’s all for now" : "Close"}
      </Button>
    </Sheet>
  );
}

/** Small drawings made of the same blocks as the weeks. */
function BringIcon({ kind }: { kind: "say" | "google" | "file" }) {
  return (
    <svg className={`bring-icon bring-icon--${kind}`} viewBox="0 0 36 28" aria-hidden="true">
      {kind === "say" && (
        <>
          <rect x="1" y="3" width="34" height="16" rx="6" />
          <path d="M8 19 L8 26 L15 19 Z" />
        </>
      )}
      {kind === "google" && (
        <>
          <rect x="1" y="4" width="34" height="22" rx="4" />
          <path d="M3 7 L18 17 L33 7" fill="none" strokeWidth="2.4" />
        </>
      )}
      {kind === "file" && (
        <>
          <rect x="6" y="1" width="24" height="26" rx="4" />
          <rect className="bring-line" x="11" y="8" width="14" height="3" rx="1.5" />
          <rect className="bring-line" x="11" y="14" width="10" height="3" rx="1.5" />
        </>
      )}
    </svg>
  );
}
