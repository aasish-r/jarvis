import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiErrorOf } from "../api/errors";
import { Banner, Button, Field, Heading, Input, Text } from "../ui";

interface Props {
  onChangePassword: (
    currentPassword: string,
    newPassword: string,
  ) => Promise<void>;
  onSignOut: () => void;
}

function messageFor(error: unknown): string {
  // The one error adapter owns the wire envelopes; prefer a server-written
  // message and fall back to the error's own text, preserving the old copy.
  const normalized = apiErrorOf(error);
  if (normalized.serverMessage && normalized.message) return normalized.message;
  if (error instanceof Error && error.message) return error.message;
  return "Could not change your password. Try again.";
}

export function ChangePassword({ onChangePassword, onSignOut }: Props) {
  const navigate = useNavigate();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (newPassword.length < 8) {
      setError("New password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (!currentPassword) {
      setError("Enter your current or temporary password.");
      return;
    }
    setError("");
    setLoading(true);
    try {
      await onChangePassword(currentPassword, newPassword);
      navigate("/", { replace: true });
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-bg-page flex items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <Heading as="h1" variant="display" className="text-center mb-8">
          Jarvis
        </Heading>
        <Heading as="h2" variant="section">
          Choose a new password
        </Heading>
        <Text as="p" variant="muted" className="mt-1">
          You signed in with a temporary password. Choose a new password to
          continue.
        </Text>
        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <Field
            label="Current or temporary password"
            htmlFor="current-password"
          >
            <Input
              id="current-password"
              type="password"
              autoComplete="current-password"
              placeholder="Current or temporary password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
            />
          </Field>
          <Field label="New password" htmlFor="new-password">
            <Input
              id="new-password"
              type="password"
              autoComplete="new-password"
              placeholder="New password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </Field>
          <Field label="Confirm password" htmlFor="confirm-password">
            <Input
              id="confirm-password"
              type="password"
              autoComplete="new-password"
              placeholder="Confirm password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
            />
          </Field>
          {error && <Banner tone="danger">{error}</Banner>}
          <Button type="submit" fullWidth loading={loading}>
            Change password
          </Button>
        </form>
        {/* Escape hatch: the change-scoped token expires after 30 minutes, and
            /login would route an authenticated user straight back here. */}
        <div className="mt-6 text-center">
          <Button variant="text" onClick={onSignOut}>
            Use a different account
          </Button>
        </div>
      </div>
    </div>
  );
}
