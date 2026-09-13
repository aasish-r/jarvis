import { useState, type FormEvent } from "react";
import { Button, Card, Field, Heading, InlineInput, SectionLabel, Text } from "../ui";
import { buildDeficitSummary } from "../lib/buildDeficitSummary";
import type { DeficitSummary } from "../types/fitness";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface DeficitPayload extends Record<string, unknown> {
  window?: string;
  summary?: DeficitSummary;
}

export function DeficitView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<DeficitPayload>) {
  const viewActions = useViewActions();
  const [activity, setActivity] = useState("");
  const [busy, setBusy] = useState(false);
  const [logged, setLogged] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logWorkout =
    componentId && viewActions ? actions?.log_workout : undefined;
  const summary = payload.summary;
  if (!summary) return null;
  const display = buildDeficitSummary(summary);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const logType = activity.trim();
    if (!viewActions || !componentId || !logType) return;
    setBusy(true);
    setError(null);
    try {
      const result = await viewActions.invokeAction(componentId, "log_workout", {
        log_type: logType,
      });
      if (result.status === "executed") {
        setLogged(true);
        setActivity("");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not log workout.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card data-testid="deficit-view" padding="md" className="space-y-3">
      <SectionLabel>Calorie deficit · last {payload.window ?? "7d"}</SectionLabel>
      {display.empty ? (
        <Text as="p" variant="dim">
          Your deficit will appear after you log or skip breakfast, lunch, and dinner.
        </Text>
      ) : (
        <>
          <div>
            <Heading variant="hero">{display.hero}</Heading>
            <Text as="p" variant="muted">
              {display.subtitle}, based on fully tracked days.
            </Text>
          </div>
          <div className="flex gap-6 border-t border-border-subtle pt-3">
            <div>
              <Text as="p" variant="label">From eating less</Text>
              <Text as="p" variant="body">
                {Math.round(summary.from_diet).toLocaleString()} kcal
              </Text>
            </div>
            <div>
              <Text as="p" variant="label">From activity</Text>
              <Text as="p" variant="body">
                {Math.round(summary.from_workouts).toLocaleString()} kcal
              </Text>
            </div>
          </div>
        </>
      )}
      {logWorkout && (
        <form
          className="flex items-end gap-2 border-t border-border-subtle pt-3"
          data-testid="deficit-log-form"
          onSubmit={submit}
        >
          <Field
            label="Log activity"
            htmlFor="deficit-workout-input"
            className="flex-1"
          >
            <InlineInput
              id="deficit-workout-input"
              placeholder="e.g. 5k run"
              value={activity}
              onChange={(event) => {
                setActivity(event.target.value);
                setLogged(false);
              }}
            />
          </Field>
          <Button
            type="submit"
            size="sm"
            variant="ghost"
            loading={busy}
            disabled={!activity.trim()}
            data-testid="deficit-log-submit"
          >
            {logged ? "Logged" : logWorkout.label}
          </Button>
          {error && (
            <span role="alert" className="text-label text-accent-red">
              {error}
            </span>
          )}
        </form>
      )}
    </Card>
  );
}
