import { AssistantConversation } from "../components/AssistantConversation";
import { GCalReauthBanner } from "../components/GCalReauthBanner";

// TODO Phase 10: also mount GCalReauthBanner at top of Planner page
export function Today() {
  const today = new Date();
  const dateLabel = today
    .toLocaleDateString("en-US", {
      weekday: "long",
      month: "long",
      day: "numeric",
    })
    .toUpperCase();
  return (
    <div className="max-w-[640px] mx-auto">
      <GCalReauthBanner />
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
        {dateLabel}
      </p>
      <AssistantConversation />
    </div>
  );
}
