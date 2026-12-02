import { useSearchParams } from "react-router-dom";
import { useHealthPage } from "../hooks/useHealthPage";
import { Button } from "../ui";

/** Most prompts shown above the composer at once. */
const MAX_PROMPTS = 3;

/**
 * Health prompts above the composer (#555): quiet chips built from the owner's
 * data. Tapping one hands its text to the composer as a draft; nothing is sent
 * and nothing posts into the thread. Rendered only on `/health`, and only while
 * the page read model has prompts to offer.
 *
 * Prompts are the owner's own: the composer sits outside the page's profile
 * context, so while a shared record is open (`?profile=`) it shows none rather
 * than the viewer's own (the server sends none to a shared viewer either).
 */
export function HealthPrompts({ onPick }: { onPick(text: string): void }) {
  const [searchParams] = useSearchParams();
  const viewingShared = searchParams.has("profile");
  const { data } = useHealthPage(!viewingShared);
  if (viewingShared) return null;
  const prompts = (data?.prompts ?? []).slice(0, MAX_PROMPTS);
  if (prompts.length === 0) return null;
  return (
    <ul aria-label="Jarvis suggests" className="mb-2 flex flex-wrap gap-2">
      {prompts.map((prompt) => (
        <li key={`${prompt.kind}:${prompt.tip_key ?? prompt.text}`}>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => onPick(prompt.text)}
          >
            {prompt.text}
          </Button>
        </li>
      ))}
    </ul>
  );
}
