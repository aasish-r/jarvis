import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { OAuthCallbackToast } from "../components/OAuthCallbackToast";
import { SettingsRail } from "../components/settings/SettingsRail";
import { SettingsSectionPanels } from "../components/settings/SettingsSectionPanels";
import { useSettingsSectionStates } from "../hooks/useSettingsSectionStates";
import {
  DEFAULT_SETTINGS_SECTION,
  SETTINGS_SECTIONS,
  isSettingsSectionId,
  settingsPath,
} from "../lib/settingsSections";
import { Heading, useIsMobileLayout } from "../ui";

/**
 * Settings (#556): a rail of six sections, each with its live state, beside
 * one section's panels at a time. Each section has its own address
 * (`/settings/<section>`); `/settings` opens You, and the Google sign-in
 * return (`/settings?gcal=…`) opens Connections so its toast still fires. On a
 * phone the rail is a list and a section opens with a way back to it.
 */
export default function Settings() {
  const { section } = useParams<{ section?: string }>();
  const [searchParams] = useSearchParams();
  const isMobile = useIsMobileLayout();
  const states = useSettingsSectionStates();

  if (section !== undefined && !isSettingsSectionId(section)) {
    return <Navigate to={settingsPath(DEFAULT_SETTINGS_SECTION)} replace />;
  }

  // The toast clears its query once shown, so move to Connections' own
  // address first and keep the query for the toast to read.
  if (section === undefined && searchParams.has("gcal")) {
    return (
      <Navigate
        to={{
          pathname: settingsPath("connections"),
          search: searchParams.toString(),
        }}
        replace
      />
    );
  }

  const current =
    section !== undefined && isSettingsSectionId(section)
      ? section
      : isMobile
        ? null
        : DEFAULT_SETTINGS_SECTION;

  const label = SETTINGS_SECTIONS.find((s) => s.id === current)?.label;

  return (
    <div>
      <OAuthCallbackToast />
      {isMobile ? (
        current === null ? (
          <div>
            <Heading variant="hero" className="px-4 pt-8">
              Settings
            </Heading>
            <SettingsRail current={null} states={states} list />
          </div>
        ) : (
          <div className="px-4 pb-12 pt-6">
            <Link
              to="/settings"
              className="inline-flex min-h-11 items-center text-body-sm text-accent-umber"
            >
              All settings
            </Link>
            <section aria-label={label} className="mt-4">
              <SettingsSectionPanels id={current} />
            </section>
          </div>
        )
      ) : (
        <div className="mx-auto max-w-[960px] px-4 pt-8">
          <Heading variant="hero">Settings</Heading>
          <div className="mt-6 flex items-start gap-6 pb-12">
            <SettingsRail current={current} states={states} />
            <section aria-label={label} className="min-w-0 flex-1">
              {current ? <SettingsSectionPanels id={current} /> : null}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
