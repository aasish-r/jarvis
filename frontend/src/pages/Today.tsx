import { AssistantConversation } from "../components/AssistantConversation";
import { GCalReauthBanner } from "../components/GCalReauthBanner";
import { SectionLabel } from "../ui";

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
      <SectionLabel as="p" className="mb-6">
        {dateLabel}
      </SectionLabel>
      <AssistantConversation />
    </div>
  );
}
