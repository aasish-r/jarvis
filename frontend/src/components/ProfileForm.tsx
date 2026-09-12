import { useState } from "react";
import { useProfile } from "../hooks/useProfile";
import type { UserProfile } from "../types/profile";

const SEX_OPTIONS: { value: "male" | "female" | "other"; label: string }[] = [
  { value: "male", label: "Male" },
  { value: "female", label: "Female" },
  { value: "other", label: "Other" },
];

interface FormState {
  sex_at_birth: "male" | "female" | "other" | "";
  birth_year: string;
  height_cm: string;
}

function fromProfile(profile: UserProfile): FormState {
  return {
    sex_at_birth: profile.sex_at_birth ?? "",
    birth_year: profile.birth_year != null ? String(profile.birth_year) : "",
    height_cm: profile.height_cm != null ? String(profile.height_cm) : "",
  };
}

export function ProfileForm() {
  const { profile, isLoading } = useProfile();
  if (isLoading || !profile) {
    return (
      <section className="border border-border-subtle rounded-lg p-5 mb-6">
        <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
          Profile
        </h2>
        <p className="text-xs text-text-muted">Loading…</p>
      </section>
    );
  }
  // Re-mount the inner form when the profile identity changes so the
  // initial state seeded from props stays in sync.
  return <ProfileFormInner key={profile.user_id} profile={profile} />;
}

function ProfileFormInner({ profile }: { profile: UserProfile }) {
  const { save } = useProfile();
  const [form, setForm] = useState<FormState>(() => fromProfile(profile));
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">(
    "idle",
  );

  const currentYear = new Date().getFullYear();

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const birthYearNum =
      form.birth_year === "" ? null : Number(form.birth_year);
    const heightNum = form.height_cm === "" ? null : Number(form.height_cm);

    if (
      birthYearNum !== null &&
      (birthYearNum < 1900 || birthYearNum > currentYear)
    ) {
      setStatus("error");
      return;
    }
    if (heightNum !== null && (heightNum <= 0 || heightNum > 300)) {
      setStatus("error");
      return;
    }

    setStatus("saving");
    try {
      await save({
        sex_at_birth: form.sex_at_birth === "" ? null : form.sex_at_birth,
        birth_year: birthYearNum,
        height_cm: heightNum,
      });
      setStatus("saved");
    } catch {
      setStatus("error");
    }
  }

  const inputCls =
    "w-full bg-transparent border border-border-subtle rounded-md px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-border-focus";
  const labelCls = "block text-xs text-text-secondary mb-1";

  return (
    <section className="border border-border-subtle rounded-lg p-5 mb-6">
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Profile
      </h2>
      <p className="text-xs text-text-secondary mb-4">
        We use these to compute your daily calorie target.
      </p>

      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label htmlFor="sex" className={labelCls}>
            Sex at birth
          </label>
          <select
            id="sex"
            value={form.sex_at_birth}
            onChange={(e) =>
              setForm((f) => ({
                ...f,
                sex_at_birth: e.target.value as FormState["sex_at_birth"],
              }))
            }
            className={inputCls}
          >
            <option value="">Select…</option>
            {SEX_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="birth_year" className={labelCls}>
            Birth year
          </label>
          <input
            id="birth_year"
            type="number"
            inputMode="numeric"
            min={1900}
            max={currentYear}
            placeholder="e.g. 1992"
            value={form.birth_year}
            onChange={(e) =>
              setForm((f) => ({ ...f, birth_year: e.target.value }))
            }
            className={inputCls}
          />
        </div>

        <div>
          <label htmlFor="height_cm" className={labelCls}>
            Height (cm)
          </label>
          <input
            id="height_cm"
            type="number"
            inputMode="decimal"
            step="0.1"
            min={0}
            max={300}
            placeholder="e.g. 178"
            value={form.height_cm}
            onChange={(e) =>
              setForm((f) => ({ ...f, height_cm: e.target.value }))
            }
            className={inputCls}
          />
        </div>

        <div className="flex items-center gap-3 pt-1">
          <button
            type="submit"
            disabled={status === "saving"}
            className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
          >
            {status === "saving" ? "Saving..." : "Save profile"}
          </button>
          {status === "saved" && (
            <span className="text-xs text-text-muted">Saved</span>
          )}
          {status === "error" && (
            <span className="text-xs text-accent-red">
              Couldn't save — check the values and try again.
            </span>
          )}
          {profile.is_complete && status === "idle" && (
            <span className="text-xs text-text-muted">Profile complete</span>
          )}
        </div>
      </form>
    </section>
  );
}
