import { useState } from "react";
import { useSettings } from "../hooks/useSettings";
import type { ConsentFamily } from "../types/settings";
import { Card, Divider, Heading, SectionLabel, Text, Toggle } from "../ui";

interface FamilySpec {
  family: ConsentFamily;
  label: string;
  description: string;
}

const FAMILIES: FamilySpec[] = [
  {
    family: "journal",
    label: "Journal",
    description:
      "Your journal entries, reflections, and the patterns the coach notices in them.",
  },
  {
    family: "calendar_timetable",
    label: "Calendar and timetable",
    description:
      "Your calendar's busy/free blocks, the timetable you declare, and your day plan.",
  },
  {
    family: "activity_health",
    label: "Activity and health",
    description:
      "Workouts, activity, sleep, attention, and health records. Off until you allow it.",
  },
  {
    family: "cycle",
    label: "Cycle",
    description: "Menstrual-cycle context. Off until you allow it.",
  },
];

/**
 * "What the coach may read" — one switch per consent family (#171).
 *
 * A family's switch is stored in the existing settings API (`coach_sources`);
 * turning it off stops new coach reads and signals but deletes nothing.
 */
export function ConsentPanel() {
  const { settings, loading, update } = useSettings();
  const [pending, setPending] = useState<ConsentFamily | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (loading || !settings) return null;

  const sources = settings.coach_sources;

  const toggle = async (family: ConsentFamily) => {
    setPending(family);
    setError(null);
    try {
      await update({ coach_sources: { [family]: !sources[family] } });
    } catch {
      setError("Could not save that change. Please try again.");
    } finally {
      setPending(null);
    }
  };

  return (
    <Card as="section" padding="lg" aria-labelledby="coach-consent-heading">
      <SectionLabel>What the coach may read</SectionLabel>
      <Heading id="coach-consent-heading" variant="section" className="mt-1">
        Consent
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        Choose which parts of your life the coach may use. Turning a family off
        stops new coach reads and signals from it. Data already stored is kept
        and never deleted.
      </Text>
      <div className="mt-4">
        {FAMILIES.map((spec, index) => (
          <div key={spec.family}>
            {index > 0 ? <Divider /> : null}
            <div className="flex items-start justify-between gap-4 py-3">
              <div>
                <Text variant="body-strong">{spec.label}</Text>
                <Text variant="muted" as="p" className="mt-0.5">
                  {spec.description}
                </Text>
              </div>
              <Toggle
                checked={sources[spec.family]}
                onChange={() => {
                  void toggle(spec.family);
                }}
                disabled={pending !== null}
                label={`Allow the coach to read ${spec.label.toLowerCase()}`}
              />
            </div>
          </div>
        ))}
      </div>
      {error ? (
        <Text role="alert" variant="muted" as="p" className="mt-2">
          {error}
        </Text>
      ) : null}
    </Card>
  );
}
