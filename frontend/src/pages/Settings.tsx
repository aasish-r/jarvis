import { ConsentPanel } from "../components/ConsentPanel";
import { CoachMethodsPanel } from "../components/CoachMethodsPanel";
import { GoogleCalendarPanel } from "../components/GoogleCalendarPanel";
import { NotificationsPanel } from "../components/NotificationsPanel";
import { OAuthCallbackToast } from "../components/OAuthCallbackToast";
import { ProfileForm } from "../components/ProfileForm";
import { WellbeingPanel } from "../components/WellbeingPanel";

export default function Settings() {
  return (
    <div className="max-w-2xl mx-auto py-8 px-4">
      <OAuthCallbackToast />
      <h1 className="font-serif text-2xl text-text-primary mb-8">Settings</h1>
      <ProfileForm />
      <ConsentPanel />
      <CoachMethodsPanel />
      <NotificationsPanel />
      <WellbeingPanel />
      <GoogleCalendarPanel />
    </div>
  );
}
