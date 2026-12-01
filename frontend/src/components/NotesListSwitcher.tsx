import { useRef, useState } from "react";
import { Button, Chip, Heading, OptionRow, Popover, SectionLabel } from "../ui";
import type { NoteList } from "../types/notes";

/** `↳ <first linked task>` plus ` +N` when the list carries more. */
function linkedTaskLabel(list: NoteList): string | null {
  const tasks = list.linked_tasks ?? [];
  if (tasks.length === 0) return null;
  return `↳ ${tasks[0].title}${tasks.length > 1 ? ` +${tasks.length - 1}` : ""}`;
}

export function LinkedTaskChip({ list }: { list: NoteList }) {
  const label = linkedTaskLabel(list);
  if (!label) return null;
  return (
    <Chip variant="gold" micro className="max-w-full">
      <span className="min-w-0 truncate">{label}</span>
    </Chip>
  );
}

/**
 * The Notes page heading, which is also the list switcher: the selected list's
 * name (or "Notes") with a chevron, opening a popover of every list.
 */
export function NotesListSwitcher({
  lists,
  selectedList,
  onSelect,
  onNewList,
}: {
  lists: NoteList[];
  selectedList: NoteList | null;
  onSelect: (id: string) => void;
  /** Called with the heading button, so the new-list form anchors to it. */
  onNewList: (anchor: HTMLButtonElement | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);

  function close() {
    setOpen(false);
    buttonRef.current?.focus();
  }

  return (
    <>
      <Heading variant="section" as="h1" className="max-w-full">
        {/* A plain button inherits the heading's type (preflight sets
            `font: inherit`), so the list name still reads as the page title. */}
        <button
          ref={buttonRef}
          type="button"
          aria-haspopup="listbox"
          aria-expanded={open}
          className="inline-flex max-w-full items-center gap-1.5 rounded-md text-left text-text-primary hover:text-accent-gold-dark"
          onClick={() => setOpen((value) => !value)}
        >
          <span className="truncate">{selectedList?.name ?? "Notes"}</span>
          <span aria-hidden="true" className="text-text-muted">
            ▾
          </span>
        </button>
      </Heading>
      <Popover
        open={open}
        onClose={close}
        anchorRef={buttonRef}
        width={280}
        role="group"
        padded={false}
        className="p-2"
      >
        <SectionLabel className="px-2 pb-1">Your lists</SectionLabel>
        <div
          role="listbox"
          aria-label="Your lists"
          className="max-h-80 overflow-y-auto"
        >
          {lists.map((list) => (
            <OptionRow
              key={list.id}
              variant="flush"
              role="option"
              aria-selected={list.id === selectedList?.id}
              selected={list.id === selectedList?.id}
              onClick={() => {
                onSelect(list.id);
                close();
              }}
            >
              <span className="flex w-full min-w-0 items-center gap-2">
                <span className="min-w-0 flex-1 truncate text-body-sm text-text-primary">
                  {list.name}
                </span>
                <span className="shrink-0 text-label text-text-dim">
                  {list.note_count}
                </span>
              </span>
              <LinkedTaskChip list={list} />
            </OptionRow>
          ))}
        </div>
        <Button
          variant="ghost"
          size="sm"
          fullWidth
          className="mt-2 border-dashed"
          onClick={() => {
            setOpen(false);
            onNewList(buttonRef.current);
          }}
        >
          + New list
        </Button>
      </Popover>
    </>
  );
}
