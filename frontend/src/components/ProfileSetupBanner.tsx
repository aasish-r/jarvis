import { Link } from "react-router-dom";
import { settingsPath } from "../lib/settingsSections";

export function ProfileSetupBanner() {
  return (
    <div className="mb-4 px-3 py-2 rounded-md border border-border-subtle bg-accent-gold-pale/20 text-sm">
      <Link
        to={settingsPath("you")}
        className="text-text-secondary hover:text-text-primary"
      >
        Set up your profile to see your daily kcal target →
      </Link>
    </div>
  );
}
