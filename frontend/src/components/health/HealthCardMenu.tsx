import { useRef, useState } from "react";
import { IconButton, MenuItem, Popover } from "../../ui";

/** The ⋯ menu on a Health card: Pin to top / Hide (#555). */
export function HealthCardMenu({
  title,
  pinned,
  onPlace,
}: {
  title: string;
  pinned: boolean;
  onPlace: (placement: { pinned?: boolean; hidden?: boolean }) => void;
}) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLSpanElement>(null);
  const choose = (placement: { pinned?: boolean; hidden?: boolean }) => {
    setOpen(false);
    onPlace(placement);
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
        <MenuItem onClick={() => choose({ pinned: !pinned })}>
          {pinned ? "Unpin" : "Pin to top"}
        </MenuItem>
        <MenuItem onClick={() => choose({ hidden: true })}>Hide</MenuItem>
      </Popover>
    </>
  );
}
