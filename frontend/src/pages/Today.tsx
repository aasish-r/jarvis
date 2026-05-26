import { Link } from "react-router-dom";
import { GCalReauthBanner } from "../components/GCalReauthBanner";
import { useNarration } from "../hooks/useNarration";

function timeOfDayGreeting(): string {
  const h = new Date().getHours();
  if (h < 5) return "Late night, friend.";
  if (h < 12) return "Good morning.";
  if (h < 17) return "Good afternoon.";
  if (h < 22) return "Good evening.";
  return "Late night, friend.";
}

// TODO Phase 10: also mount GCalReauthBanner at top of Planner page
export function Today() {
  const { narration, loading, error } = useNarration();

  const today = new Date();
  const dateLabel = today
    .toLocaleDateString("en-US", {
      weekday: "long",
      month: "long",
      day: "numeric",
    })
    .toUpperCase();
  const fallbackGreeting = timeOfDayGreeting();

  return (
    <div className="max-w-[640px] mx-auto">
      <GCalReauthBanner />
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
        {dateLabel}
      </p>

      {loading && (
        <p className="font-serif text-2xl text-text-primary leading-snug">
          {fallbackGreeting}
        </p>
      )}

      {error && (
        <div>
          <p className="font-serif text-2xl text-text-primary leading-snug mb-4">
            {fallbackGreeting}
          </p>
          <p className="font-serif text-sm text-text-secondary leading-relaxed">
            Jarvis is still waking up. Check back shortly.
          </p>
        </div>
      )}

      {narration && (
        <div>
          <h1 className="font-serif text-[32px] font-normal text-text-primary leading-[1.15] tracking-tight mb-6">
            {narration.greeting}
          </h1>

          <p className="font-serif text-[15px] text-text-secondary leading-[1.7] mb-4">
            {narration.narration}
          </p>

          {narration.affirmation && (
            <p className="font-serif text-sm italic text-text-secondary mb-6">
              {narration.affirmation}
            </p>
          )}

          <p className="font-serif text-sm text-text-secondary mb-8">
            {narration.question}
          </p>

          <div className="flex flex-col gap-3 mb-12">
            <Link
              to="/journal"
              className="inline-flex items-center justify-center px-5 py-2.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active w-fit"
            >
              Write tonight's entry →
            </Link>
            <button className="inline-flex items-center justify-center px-4 py-2.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip w-fit">
              Just log something
            </button>
          </div>

          {narration.tending.length > 0 && (
            <div>
              <div className="border-t border-border-default pt-8 mb-4">
                <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-4">
                  What you've been tending to
                </p>
              </div>
              <div className="space-y-4">
                {narration.tending.map((item) => (
                  <div key={item.goal_name}>
                    <p className="font-serif text-sm text-text-primary font-medium">
                      {item.goal_name}
                    </p>
                    <p className="font-serif text-xs text-text-secondary mt-0.5">
                      — {item.summary}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
