import { ProfileForm } from "../components/ProfileForm";
import { TelegramLink } from "../components/TelegramLink";

export default function Settings() {
  return (
    <div className="max-w-2xl mx-auto py-8 px-4">
      <h1 className="font-serif text-2xl text-text-primary mb-8">Settings</h1>
      <ProfileForm />
      <TelegramLink />
    </div>
  );
}
