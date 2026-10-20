import { useState } from "react";
import { useSettings } from "../hooks/useSettings";
import {
  CORE_RULES,
  COACH_METHODS,
  PUSH_LEVELS,
} from "../lib/coachMethods";
import type { CoachMethodKey } from "../types/settings";
import {
  Card,
  Divider,
  Heading,
  SectionLabel,
  Select,
  Text,
  Toggle,
} from "../ui";

/**
 * Coaching method and intensity (#184, #170).
 *
 * The five optional strategies are data: switching one off changes what the
 * coach proposes. The four core rules are shown but cannot be switched off —
 * they are structure, not preference. Push level is the one global intensity
 * control; it is not a per-domain setting in v1.
 */
export function CoachMethodsPanel() {
  const { settings, loading, update } = useSettings();
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (loading || !settings) return null;
  const current = settings;

  async function toggleMethod(key: CoachMethodKey) {
    setPending(key);
    setError(null);
    try {
      await update({ coach_methods: { [key]: !current.coach_methods[key] } });
    } catch {
      setError("Could not save that change. Please try again.");
    } finally {
      setPending(null);
    }
  }

  async function setPushLevel(value: number) {
    setPending("push_level");
    setError(null);
    try {
      await update({ push_level: value });
    } catch {
      setError("Could not save that change. Please try again.");
    } finally {
      setPending(null);
    }
  }

  return (
    <Card as="section" padding="lg" aria-labelledby="coach-method-heading">
      <SectionLabel>How the coach works with you</SectionLabel>
      <Heading id="coach-method-heading" variant="section" className="mt-1">
        Method
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        The coach picks one of these when it helps. Turning one off means it is
        never proposed.
      </Text>
      <div className="mt-4">
        {COACH_METHODS.map((method, index) => (
          <div key={method.key}>
            {index > 0 ? <Divider /> : null}
            <div className="flex items-start justify-between gap-4 py-3">
              <div>
                <Text as="p" variant="body-strong">
                  {method.label}
                </Text>
                <Text as="p" variant="muted">
                  {method.description}
                </Text>
              </div>
              <Toggle
                checked={current.coach_methods[method.key]}
                disabled={pending === method.key}
                onChange={() => void toggleMethod(method.key)}
                label={method.label}
              />
            </div>
          </div>
        ))}
      </div>

      <div className="mt-6">
        <Text as="p" variant="label">
          Always true
        </Text>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          {CORE_RULES.map((rule) => (
            <li key={rule}>
              <Text as="span" variant="muted">
                {rule}
              </Text>
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-6">
        <label htmlFor="coach-push-level" className="block">
          <Text as="span" variant="label">
            Directness
          </Text>
          <Select
            id="coach-push-level"
            className="mt-1"
            value={current.push_level}
            disabled={pending === "push_level"}
            onChange={(event) => void setPushLevel(Number(event.target.value))}
          >
            {PUSH_LEVELS.map((level) => (
              <option key={level.value} value={level.value}>
                {level.label} — {level.description}
              </option>
            ))}
          </Select>
        </label>
      </div>

      {error ? (
        <Text as="p" variant="muted" className="mt-3">
          {error}
        </Text>
      ) : null}
    </Card>
  );
}
