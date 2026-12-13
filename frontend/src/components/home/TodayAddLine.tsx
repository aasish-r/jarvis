import { useMemo, useState, type KeyboardEvent } from "react";
import { useOpenTasks } from "../../hooks/useOpenTasks";
import { Button, Input, Text } from "../../ui";

interface Props {
  /** Task ids already on today's list; they are not offered again. */
  onTodayIds: ReadonlySet<string>;
  backlogCount: number;
  onPull(taskId: string): void;
  onCreate(title: string): void;
  onOpenBacklog(): void;
}

const MAX_MATCHES = 6;

/**
 * The add line: type to find an open task (backlog included) and pull it into
 * today, or create it when nothing matches. Enter acts on the highlighted row.
 */
export function TodayAddLine({
  onTodayIds,
  backlogCount,
  onPull,
  onCreate,
  onOpenBacklog,
}: Props) {
  const { tasks } = useOpenTasks();
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const query = text.trim();

  const matches = useMemo(() => {
    if (!query) return [];
    const needle = query.toLowerCase();
    return tasks
      .filter(
        (task) =>
          !onTodayIds.has(task.id) && task.title.toLowerCase().includes(needle),
      )
      .slice(0, MAX_MATCHES);
  }, [tasks, query, onTodayIds]);

  // The last option is always "Create": it is the only one when nothing matches.
  const optionCount = matches.length + (query ? 1 : 0);
  const highlighted = Math.min(active, Math.max(optionCount - 1, 0));

  function choose(index: number) {
    const match = matches[index];
    if (match) onPull(match.id);
    else if (query) onCreate(query);
    setText("");
    setActive(0);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" && optionCount > 0) {
      event.preventDefault();
      setActive((highlighted + 1) % optionCount);
    } else if (event.key === "ArrowUp" && optionCount > 0) {
      event.preventDefault();
      setActive((highlighted - 1 + optionCount) % optionCount);
    } else if (event.key === "Enter" && query) {
      event.preventDefault();
      choose(highlighted);
    } else if (event.key === "Escape") {
      setText("");
    }
  }

  return (
    <div className="mt-4 flex flex-col gap-1">
      <div className="flex items-center gap-3">
        <Input
          aria-label="Add or find a task"
          role="combobox"
          aria-expanded={optionCount > 0}
          aria-controls="today-add-options"
          aria-autocomplete="list"
          placeholder="Add or pull in a task…"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          className="flex-1"
        />
        <Button variant="text" onClick={onOpenBacklog}>
          Backlog · {backlogCount}
        </Button>
      </div>
      {optionCount > 0 ? (
        <ul
          id="today-add-options"
          role="listbox"
          aria-label="Matching tasks"
          className="rounded-lg border border-border-menu bg-bg-menu p-1.5 shadow-floating"
        >
          {matches.map((task, index) => (
            <li
              key={task.id}
              role="option"
              aria-selected={index === highlighted}
              className={`flex min-h-11 cursor-pointer items-center justify-between gap-3 rounded-md px-3 ${
                index === highlighted ? "bg-bg-chip" : ""
              }`}
              onMouseDown={(event) => {
                event.preventDefault();
                choose(index);
              }}
            >
              <Text as="span" variant="body">
                {task.title}
              </Text>
              <Text as="span" variant="muted">
                Enter to add to today
              </Text>
            </li>
          ))}
          <li
            role="option"
            aria-selected={matches.length === highlighted}
            className={`flex min-h-11 cursor-pointer items-center rounded-md px-3 ${
              matches.length === highlighted ? "bg-bg-chip" : ""
            }`}
            onMouseDown={(event) => {
              event.preventDefault();
              choose(matches.length);
            }}
          >
            <Text as="span" variant="body">
              Create ‘{query}’
            </Text>
          </li>
        </ul>
      ) : null}
    </div>
  );
}
