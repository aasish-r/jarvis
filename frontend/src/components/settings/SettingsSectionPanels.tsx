import type { SettingsSectionId } from "../../lib/settingsSections";
import { ConsentPanel } from "../ConsentPanel";
import { CoachMethodsPanel } from "../CoachMethodsPanel";
import { GoogleCalendarPanel } from "../GoogleCalendarPanel";
import { MemoryPanel } from "../MemoryPanel";
import { NotificationsPanel } from "../NotificationsPanel";
import { ProfileForm } from "../ProfileForm";
import { WellbeingAndroidCard } from "../WellbeingAndroidCard";
import { WellbeingBrowserCard } from "../WellbeingBrowserCard";
import { WellbeingDevicesCard } from "../WellbeingDevicesCard";
import { WellbeingEraseCard } from "../WellbeingEraseCard";
import { WellbeingTrackedItemsCard } from "../WellbeingTrackedItemsCard";

/** The existing panels each section holds, unchanged (#556). */
export function SettingsSectionPanels({ id }: { id: SettingsSectionId }) {
  switch (id) {
    case "you":
      return <ProfileForm />;
    case "memory":
      return <MemoryPanel />;
    case "coach":
      return (
        <div className="space-y-4">
          <ConsentPanel />
          <CoachMethodsPanel />
        </div>
      );
    case "notifications":
      return <NotificationsPanel />;
    case "connections":
      return (
        <div className="space-y-4">
          <GoogleCalendarPanel />
          <WellbeingBrowserCard />
          <WellbeingAndroidCard />
          <WellbeingDevicesCard />
        </div>
      );
    case "wellbeing":
      return (
        <div className="space-y-4">
          <WellbeingTrackedItemsCard />
          <WellbeingEraseCard />
        </div>
      );
  }
}
