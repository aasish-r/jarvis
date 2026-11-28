import type { JournalPrompt } from "../types/journal";
import { Button, Text } from "../ui";

/**
 * The page's prompts: dim serif rows with "+". Each is a question that names
 * its subject; tapping one writes it into the entry as a "Jarvis asked" line.
 * The page decides where the list sits (above the editor while the entry is
 * empty, below the text once it isn't); the rows look the same in both.
 */
export function JournalPrompts({
  prompts,
  busy,
  onPick,
}: {
  prompts: JournalPrompt[];
  busy?: boolean;
  onPick(prompt: JournalPrompt): void;
}) {
  if (prompts.length === 0) return null;
  return (
    <ul aria-label="Jarvis asks" className="flex flex-col gap-1.5">
      {prompts.map((prompt) => (
        <li key={prompt.id}>
          <Button
            variant="text"
            size="sm"
            disabled={busy}
            aria-label={`Answer: ${prompt.question}`}
            className="flex w-full items-baseline gap-2 text-left no-underline hover:no-underline"
            onClick={() => onPick(prompt)}
          >
            <Text as="span" variant="quote" tone="dim" aria-hidden="true">
              +
            </Text>
            <Text as="span" variant="quote" tone="dim">
              {prompt.question}
            </Text>
          </Button>
        </li>
      ))}
    </ul>
  );
}
