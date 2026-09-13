import { getViewComponent, type ViewPayload } from "./registry";

/**
 * Resolves a View Component id against the registry and renders it from the
 * typed payload the Assistant passed. Falls back to text when the id is unknown
 * so a stale reference never blanks the side panel.
 */
export function ViewComponentHost({
  componentId,
  payload,
}: {
  componentId: string;
  payload: ViewPayload;
}) {
  const def = getViewComponent(componentId);
  if (!def) {
    return (
      <p className="text-sm italic text-text-dim">This view isn&apos;t available yet.</p>
    );
  }
  const Component = def.component;
  return (
    <Component
      payload={payload}
      componentId={def.id}
      actions={def.actions}
    />
  );
}
