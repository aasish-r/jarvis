import { useHealthProfile } from "../contexts/HealthProfileContext";

export function HealthProfileSelector() {
  const { profiles, profileUserId, setProfileUserId } = useHealthProfile();
  if (profiles.length < 2) return null;
  return (
    <label className="block text-xs font-medium text-text-muted">
      Health profile
      <select
        aria-label="Health profile"
        value={profileUserId}
        onChange={(event) => setProfileUserId(event.currentTarget.value)}
        className="mt-1 block rounded border border-border-default bg-bg-page px-2 py-1.5 text-sm text-text-primary"
      >
        <option value={profiles[0].user_id}>Your health</option>
        {profiles.slice(1).map((profile) => (
          <option key={profile.user_id} value={profile.user_id}>
            {profile.name}’s health
          </option>
        ))}
      </select>
    </label>
  );
}
