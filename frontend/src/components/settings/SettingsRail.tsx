import { Link } from "react-router-dom";
import {
  SETTINGS_SECTIONS,
  settingsPath,
  type SettingsSectionId,
} from "../../lib/settingsSections";
import type { SettingsSectionStates } from "../../hooks/useSettingsSectionStates";
import { Text, cn } from "../../ui";

interface SettingsRailProps {
  /** The section on show; null on the phone's list screen. */
  current: SettingsSectionId | null;
  states: SettingsSectionStates;
  /** Full-width list (phone) rather than the ~200px side rail. */
  list?: boolean;
}

/** The Settings sections, each with its one-line current state (#556). */
export function SettingsRail({ current, states, list }: SettingsRailProps) {
  return (
    <nav
      aria-label="Settings sections"
      className={cn(
        "bg-bg-rail",
        list ? "w-full" : "w-[200px] shrink-0 border-r border-border-subtle",
      )}
    >
      <ul className="py-2">
        {SETTINGS_SECTIONS.map((section) => {
          const active = current === section.id;
          const state = states[section.id];
          return (
            <li key={section.id}>
              <Link
                to={settingsPath(section.id)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "block min-h-11 px-4 py-2.5 transition-colors",
                  active
                    ? "bg-accent-gold-pale text-accent-umber"
                    : "text-text-primary hover:bg-bg-chip",
                )}
              >
                <Text as="span" variant="label" className="block">
                  {section.label}
                </Text>
                {state ? (
                  <Text as="span" variant="muted" className="block truncate">
                    {state}
                  </Text>
                ) : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
