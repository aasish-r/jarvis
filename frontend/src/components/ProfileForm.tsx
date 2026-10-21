import { useState } from "react";
import { useProfile } from "../hooks/useProfile";
import type { UserProfile } from "../types/profile";
import {
  Button,
  Card,
  Field,
  Heading,
  Input,
  LoadingText,
  SectionLabel,
  Select,
  Text,
} from "../ui";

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
      <Card as="section" padding="lg" aria-labelledby="profile-heading">
        <SectionLabel>About you</SectionLabel>
        <Heading id="profile-heading" variant="section" className="mt-1">
          Profile
        </Heading>
        <LoadingText className="mt-3" />
      </Card>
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

  return (
    <Card as="section" padding="lg" aria-labelledby="profile-heading">
      <SectionLabel>About you</SectionLabel>
      <Heading id="profile-heading" variant="section" className="mt-1">
        Profile
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        We use these to compute your daily calorie target.
      </Text>

      <form onSubmit={onSubmit} className="mt-4 space-y-4">
        <Field label="Sex at birth" htmlFor="sex">
          <Select
            id="sex"
            value={form.sex_at_birth}
            onChange={(e) =>
              setForm((f) => ({
                ...f,
                sex_at_birth: e.target.value as FormState["sex_at_birth"],
              }))
            }
          >
            <option value="">Select…</option>
            {SEX_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Birth year" htmlFor="birth_year">
          <Input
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
          />
        </Field>

        <Field label="Height (cm)" htmlFor="height_cm">
          <Input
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
          />
        </Field>

        <div className="flex items-center gap-3 pt-1">
          <Button type="submit" size="sm" loading={status === "saving"}>
            Save profile
          </Button>
          {status === "saved" && (
            <Text as="span" variant="muted">
              Saved
            </Text>
          )}
          {status === "error" && (
            <Text as="span" variant="muted" className="text-accent-red">
              Couldn't save — check the values and try again.
            </Text>
          )}
          {profile.is_complete && status === "idle" && (
            <Text as="span" variant="muted">
              Profile complete
            </Text>
          )}
        </div>
      </form>
    </Card>
  );
}
