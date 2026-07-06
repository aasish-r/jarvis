import { Link } from "react-router-dom";
import type { GuidelineProgress as GuidelineProgressType } from "../types/api";

interface Props {
  guidelines: GuidelineProgressType[];
}

export function GuidelinesProgress({ guidelines }: Props) {
  const activeGuidelines = guidelines.filter((g) => g.dow_applies_today);

  if (activeGuidelines.length === 0) {
    return (
      <div className="text-center py-2">
        <p className="text-[11px] text-text-dim italic mb-1">
          No guidelines set. Add a few so Jarvis has something to steer by.
        </p>
        <Link
          to="/guidelines"
          className="text-[11px] text-accent-gold hover:underline"
        >
          Set up guidelines
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {activeGuidelines.map((g) => {
        if (g.rule_violations.length === 0) {
          return (
            <div
              key={g.guideline_id}
              className="flex items-center gap-1.5 px-3"
            >
              <span className="text-[11px] text-green-600">&#10003;</span>
              <span className="text-[11px] text-text-dim">
                {g.generic.text} &mdash; OK
              </span>
            </div>
          );
        }

        return (
          <div key={g.guideline_id} className="space-y-1 px-3">
            {g.rule_violations.map((v, i) => (
              <div key={i} className="flex items-start gap-1.5">
                <span className="text-[11px] text-accent-red shrink-0">
                  &#10007;
                </span>
                <span className="text-[11px] text-accent-red">
                  {v.summary} violates &lsquo;{v.reason}&rsquo;
                </span>
              </div>
            ))}
          </div>
        );
      })}
    </div>
  );
}
