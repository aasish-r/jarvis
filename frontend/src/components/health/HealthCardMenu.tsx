import { useRef, useState } from "react";
import { IconButton, MenuItem, Popover } from "../../ui";

/**
 * The ⋯ menu on a Health card (#576). Every card can be Archived (it moves to
 * the "Hidden:" line, Show brings it back). A condition card also has Done
 * (it moves to the "Resolved:" line, Reopen brings it back) and Delete (soft
 * delete with an Undo toast, no confirmation). There is no "Move to top".
 */
export function HealthCardMenu({
  title,
  onArchive,
  onDone,
  onDelete,
}: {
  title: string;
  onArchive: () => void;
  onDone?: () => void;
  onDelete?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLSpanElement>(null);
  const choose = (action: () => void) => {
    setOpen(false);
    action();
  };
  return (
    <>
      <span ref={anchor} className="inline-flex">
        <IconButton
          label={`${title} options`}
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          ⋯
        </IconButton>
      </span>
      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchor}
        align="end"
        width={160}
      >
        {onDone ? (
          <MenuItem onClick={() => choose(onDone)}>Done</MenuItem>
        ) : null}
        <MenuItem onClick={() => choose(onArchive)}>Archive</MenuItem>
        {onDelete ? (
          <MenuItem danger onClick={() => choose(onDelete)}>
            Delete
          </MenuItem>
        ) : null}
      </Popover>
    </>
  );
}
